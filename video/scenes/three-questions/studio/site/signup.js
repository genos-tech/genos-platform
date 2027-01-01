const EMAIL = /^[a-z0-9._-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$/i;

/** What the sign-up form says about an address: null when it is fine. */
export function emailProblem(address) {
    return EMAIL.test(address.trim()) ? null : "Please enter a valid email address.";
}
