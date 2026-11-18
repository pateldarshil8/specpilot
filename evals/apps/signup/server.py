"""JoinUp: a sign-up form with validation and a delayed confirmation banner.

The defects are substituted into the page when it is built (see the ``# DEFECT Dn`` markers), so
the served page carries no flag that says which version it is. labels.json maps each defect to the
criteria it breaks.
"""

from __future__ import annotations

import argparse
import time

from evals.apps import common

BODY = """
<section aria-labelledby="form-h"><h2 id="form-h">Create your account</h2>
<form id="signup" novalidate>
<div class="field"><label for="email">Email</label>
<input id="email" type="text" autocomplete="off"><p class="error" role="alert" data-error="email"></p></div>
<div class="field"><label for="password">Password</label>
<input id="password" type="__PASSWORD_TYPE__" autocomplete="off"><p class="error" role="alert" data-error="password"></p></div>
<div class="field"><label for="confirm">Confirm password</label>
<input id="confirm" type="password" autocomplete="off"><p class="error" role="alert" data-error="confirm"></p></div>
<div class="field"><label><input id="terms" type="checkbox"> I accept the terms of service</label>
<p class="error" role="alert" data-error="terms"></p></div>
<button type="submit">Create account</button>
</form>
<p id="banner" class="banner" role="status" hidden>Account created. A confirmation email is on its way.</p>
</section>
"""

SCRIPT = """
const TAKEN = ["taken@example.com"];
const $ = (id) => document.getElementById(id);
const setError = (name, text) => { document.querySelector('[data-error="' + name + '"]').textContent = text; };

$("signup").addEventListener("submit", (event) => {
  event.preventDefault();
  ["email", "password", "confirm", "terms"].forEach((n) => setError(n, ""));
  $("banner").hidden = true;
  const email = $("email").value.trim().toLowerCase();
  const password = $("password").value;
  let ok = true;
  if (!__EMAIL_TEST__) { setError("email", "Enter a valid email address"); ok = false; }
  else if (TAKEN.includes(email)) { setError("email", "That email is already registered"); ok = false; }
  if (password.length < __MIN_LENGTH__) { setError("password", "Password must be at least 8 characters"); ok = false; }
  if ($("confirm").value !== password) { setError("confirm", "Passwords do not match"); ok = false; }
  if (__TERMS_REQUIRED__ && !$("terms").checked) { setError("terms", "You must accept the terms"); ok = false; }
  if (!ok) { return; }
  setTimeout(() => { $("banner").hidden = false; }, __BANNER_DELAY__);
});
"""


def build(buggy: bool) -> dict[str, common.Page]:
    # DEFECT D1: an address with no dot in its domain (ana@example) is accepted
    email_test = (
        r"/^[^@\s]+@[^@\s]+$/.test(email)" if buggy else r"/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)"
    )
    # DEFECT D2: a password of 7 characters is accepted
    min_length = "7" if buggy else "8"
    # DEFECT D3: the terms checkbox is not enforced
    terms_required = "false" if buggy else "true"
    # DEFECT D4: the confirmation banner takes 8 seconds to appear
    banner_delay = "8000" if buggy else "1500"
    # DEFECT D5: the password field shows what is typed
    password_type = "text" if buggy else "password"

    body = BODY.replace("__PASSWORD_TYPE__", password_type)
    script = (
        SCRIPT.replace("__EMAIL_TEST__", email_test)
        .replace("__MIN_LENGTH__", min_length)
        .replace("__TERMS_REQUIRED__", terms_required)
        .replace("__BANNER_DELAY__", banner_delay)
    )
    return {"/": common.html(common.shell("JoinUp", body, script))}


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve JoinUp locally for manual checks.")
    parser.add_argument("--buggy", action="store_true", help="serve the version with defects")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    running = common.start(build(args.buggy), port=args.port)
    print(f"JoinUp ({'buggy' if args.buggy else 'clean'}) at {running.url}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        running.close()


if __name__ == "__main__":
    main()
