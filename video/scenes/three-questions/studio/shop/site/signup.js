/** What the sign-up form says about a name: null when it is fine. */
export function nameProblem(name) {
    return name.trim().length >= 3 ? null : "Please enter your name.";
}
