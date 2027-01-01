// Runs a real program in a real terminal and writes down every byte it prints, with the time.
// The film is drawn from that recording, so a session (and its AI calls) happens once, and the
// camera, the cuts and the words can change as often as needed.
import fs from "node:fs";
import headless from "@xterm/headless";
import pty from "node-pty";

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export const KEYS = {
    enter: "\r",
    escape: "\x1b",
    tab: "\t",
    up: "\x1b[A",
    down: "\x1b[B",
    clear: "\x15",
};

export class Session {
    /** `clock` gives seconds: share one between the terminal and the app's camera. */
    constructor(command, args, { cwd, env, cols, rows, clock }) {
        this.size = { cols, rows };
        this.clock = clock;
        this.events = [];
        this.marks = {};
        this.term = new headless.Terminal({ cols, rows, scrollback: 5000, allowProposedApi: true });
        this.quietSince = Date.now();
        this.pty = pty.spawn(command, args, { name: "xterm-256color", cols, rows, cwd, env });
        // The program asks its terminal questions (colours, cursor place); this one answers.
        this.term.onData((d) => this.pty.write(d));
        this.pty.onData((data) => {
            this.events.push([this.clock(), data]);
            this.term.write(data);
            this.quietSince = Date.now();
        });
        this.ended = new Promise((r) => this.pty.onExit(r));
    }

    /** What the screen shows now, as text. */
    screen() {
        const b = this.term.buffer.active;
        return Array.from(
            { length: this.size.rows },
            (_, y) => b.getLine(b.baseY + y)?.translateToString(true) ?? ""
        ).join("\n");
    }

    /** Everything that is still in the scrollback, as text. */
    history() {
        const b = this.term.buffer.active;
        return Array.from({ length: b.length }, (_, y) =>
            b.getLine(y).translateToString(true)
        ).join("\n");
    }

    /** Until the screen shows `what`; a line broken by the edge of the window still counts. */
    async waitFor(what, seconds = 60) {
        const end = Date.now() + seconds * 1000;
        while (Date.now() < end) {
            const text = this.screen();
            if (typeof what === "function" ? what(text) : what.test(text.replace(/\s+/g, " ")))
                return text;
            await sleep(50);
        }
        throw new Error(`Waited ${seconds} s for ${what}. The screen:\n${this.screen()}`);
    }

    /** Until nothing has been printed for a while. */
    async quiet(ms = 800, seconds = 60) {
        const end = Date.now() + seconds * 1000;
        while (Date.now() < end && Date.now() - this.quietSince < ms) await sleep(50);
    }

    /** Types like a person: one key at a time. */
    async type(text, ms = 45) {
        for (const key of text) {
            this.pty.write(key);
            await sleep(ms);
        }
    }

    /** Pastes as a terminal does, in one piece: line ends stay inside the input. */
    paste(text) {
        this.pty.write(`\x1b[200~${text.replaceAll("\n", "\r")}\x1b[201~`);
    }

    press(key) {
        this.pty.write(KEYS[key] ?? key);
    }

    /** Names this moment, so that the scene can cut to it. */
    mark(name) {
        this.marks[name] = this.clock();
    }

    save(file) {
        fs.writeFileSync(
            file,
            JSON.stringify({ ...this.size, marks: this.marks, events: this.events })
        );
    }

    close() {
        this.pty.kill();
    }
}
