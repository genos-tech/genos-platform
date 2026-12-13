/** Reads the signup form. Returns the address to store, or an error to show. */
export function readSignup({ email = "" }) {
    const address = email.trim().toLowerCase();
    if (address === "") return { error: "Enter your email address." };
    return { address };
}
