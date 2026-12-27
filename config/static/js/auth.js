document.querySelectorAll("[data-show-password]").forEach((passwordToggle) => {
  const password = document.getElementById(passwordToggle.getAttribute("aria-controls"));
  if (!password) return;
  passwordToggle.hidden = false;
  passwordToggle.addEventListener("click", () => {
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    passwordToggle.textContent = show ? "Hide" : "Show";
  });
});

const signIn = document.querySelector("[data-sign-in]");
if (signIn) {
  const button = signIn.querySelector("[data-sign-in-button]");
  const status = signIn.querySelector("[data-sign-in-status]");
  signIn.addEventListener("submit", () => {
    button.disabled = true;
    button.textContent = "Signing in…";
    status.textContent = "Signing in.";
  });
  window.addEventListener("pageshow", () => {
    button.disabled = false;
    button.textContent = "Sign In";
    status.textContent = "";
  });
}

const activationForm = document.querySelector("[data-activation-form]");
if (activationForm) {
  const button = activationForm.querySelector("[data-activate-button]");
  const status = activationForm.querySelector("[data-activation-status]");
  activationForm.addEventListener("submit", () => {
    button.disabled = true;
    button.textContent = "Activating account…";
    status.textContent = "Activating your account.";
  });
  window.addEventListener("pageshow", () => {
    button.disabled = false;
    button.textContent = "Activate Account";
    status.textContent = "";
  });
}
