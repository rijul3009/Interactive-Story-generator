/**
 * StoryGen AI — SPA Authentication Logic (/login and /signup)
 */

import { navigate, setCachedUser, checkAuthStatus } from './router.js';

const FLASH_MESSAGE_KEY = 'storygen_auth_flash';
const FLASH_EMAIL_KEY = 'storygen_auth_prefill_email';

const EMAIL_PATTERN = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/;
const NAME_PATTERN = /^[A-Za-z][A-Za-z\s'\-]{0,49}$/;

const EYE_OPEN_SVG = `
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
`;

const EYE_CLOSED_SVG = `
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d="M17.94 17.94A10.94 10.94 0 0 1 12 19c-6.5 0-10-7-10-7a18.45 18.45 0 0 1 5.06-5.94" />
    <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c6.5 0 10 7 10 7a18.5 18.5 0 0 1-2.16 3.19" />
    <path d="M14.12 14.12a3 3 0 1 1-4.24-4.24" />
    <line x1="2" y1="2" x2="22" y2="22" />
  </svg>
`;

const showAlert = (alertEl, message, type = 'error') => {
  if (!alertEl) return;
  const textEl = alertEl.querySelector('.auth-alert-text');
  if (textEl) textEl.textContent = message;
  alertEl.classList.remove('auth-alert--success', 'auth-alert--error', 'is-visible');
  alertEl.classList.add(type === 'success' ? 'auth-alert--success' : 'auth-alert--error', 'is-visible');
};

const hideAlert = (alertEl) => {
  alertEl?.classList.remove('is-visible');
};

const setFieldError = (inputId, message) => {
  const input = document.getElementById(inputId);
  const errorEl = document.getElementById(`${inputId}Error`);
  if (input) {
    input.classList.toggle('has-error', Boolean(message));
    input.setAttribute('aria-invalid', message ? 'true' : 'false');
  }
  if (errorEl) {
    errorEl.textContent = message || '';
    errorEl.classList.toggle('is-visible', Boolean(message));
  }
};

const clearErrors = (ids) => ids.forEach((id) => setFieldError(id, ''));

const setSubmitLoading = (button, isLoading, loadingLabel, defaultLabel) => {
  if (!button) return;
  button.disabled = isLoading;
  button.classList.toggle('is-loading', isLoading);
  const label = button.querySelector('.btn-label');
  if (label) label.textContent = isLoading ? loadingLabel : defaultLabel;
};

const validatePassword = (password) => {
  if (!password) return 'Password is required.';
  if (password.length < 8) return 'Password must be at least 8 characters long.';
  if (!/[A-Za-z]/.test(password)) return 'Password must include at least one letter.';
  if (!/\d/.test(password)) return 'Password must include at least one number.';
  return '';
};

const initPasswordToggles = () => {
  document.querySelectorAll('[data-toggle-password]').forEach((btn) => {
    const targetId = btn.getAttribute('data-toggle-password');
    const input = document.getElementById(targetId);
    if (!input) return;

    btn.innerHTML = EYE_OPEN_SVG;
    btn.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.innerHTML = show ? EYE_CLOSED_SVG : EYE_OPEN_SVG;
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      btn.setAttribute('aria-pressed', String(show));
    });
  });
};

const initLoginForm = () => {
  const form = document.getElementById('loginForm');
  if (!form) return;

  const alertEl = document.getElementById('loginAlert');
  const submitBtn = document.getElementById('loginSubmitBtn');
  const emailInput = document.getElementById('loginEmail');
  const passwordInput = document.getElementById('loginPassword');
  const fieldIds = ['loginEmail', 'loginPassword'];

  fieldIds.forEach((id) => {
    document.getElementById(id)?.addEventListener('input', () => setFieldError(id, ''));
  });

  window.addEventListener('storygen:enter-login', async () => {
    hideAlert(alertEl);
    clearErrors(fieldIds);
    setSubmitLoading(submitBtn, false, 'Logging in...', 'Login');

    const flash = sessionStorage.getItem(FLASH_MESSAGE_KEY);
    const prefillEmail = sessionStorage.getItem(FLASH_EMAIL_KEY);

    if (flash) {
      showAlert(alertEl, flash, 'success');
      sessionStorage.removeItem(FLASH_MESSAGE_KEY);
      if (prefillEmail && emailInput) {
        emailInput.value = prefillEmail;
        sessionStorage.removeItem(FLASH_EMAIL_KEY);
      }
      passwordInput.value = '';
      setTimeout(() => passwordInput?.focus(), 80);
      return;
    }

    const user = await checkAuthStatus(true);
    if (user) {
      navigate('/app', { replace: true, skipAuthCheck: true });
    }
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    hideAlert(alertEl);
    clearErrors(fieldIds);

    const email = emailInput.value.trim();
    const password = passwordInput.value;
    let hasError = false;

    if (!email) {
      setFieldError('loginEmail', 'Email address is required.');
      hasError = true;
    } else if (!EMAIL_PATTERN.test(email)) {
      setFieldError('loginEmail', 'Please enter a valid email address.');
      hasError = true;
    }
    if (!password) {
      setFieldError('loginPassword', 'Password is required.');
      hasError = true;
    }
    if (hasError) return;

    setSubmitLoading(submitBtn, true, 'Logging in...', 'Login');

    try {
      const response = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ email, password }),
      });
      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        if (data.fieldErrors?.email) setFieldError('loginEmail', data.fieldErrors.email);
        if (data.fieldErrors?.password) setFieldError('loginPassword', data.fieldErrors.password);
        showAlert(alertEl, data.error || 'Invalid email or password. Please try again.', 'error');
        passwordInput.value = '';
        passwordInput.focus();
        return;
      }

      setCachedUser(data.user);
      form.reset();
      showAlert(alertEl, data.message || 'Welcome back!', 'success');
      setTimeout(() => {
        navigate('/app', { skipAuthCheck: true });
      }, 420);
    } catch {
      showAlert(alertEl, 'Unable to reach the server. Please try again.', 'error');
    } finally {
      setSubmitLoading(submitBtn, false, 'Logging in...', 'Login');
    }
  });
};

const initSignupForm = () => {
  const form = document.getElementById('signupForm');
  if (!form) return;

  const alertEl = document.getElementById('signupAlert');
  const submitBtn = document.getElementById('signupSubmitBtn');
  const fieldIds = [
    'signupFirstName',
    'signupMiddleName',
    'signupLastName',
    'signupEmail',
    'signupPassword',
  ];

  const apiToInputId = {
    firstName: 'signupFirstName',
    middleName: 'signupMiddleName',
    lastName: 'signupLastName',
    email: 'signupEmail',
    password: 'signupPassword',
  };

  fieldIds.forEach((id) => {
    document.getElementById(id)?.addEventListener('input', () => setFieldError(id, ''));
  });

  window.addEventListener('storygen:enter-signup', () => {
    hideAlert(alertEl);
    clearErrors(fieldIds);
    setSubmitLoading(submitBtn, false, 'Creating account...', 'Create Account');
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    hideAlert(alertEl);
    clearErrors(fieldIds);

    const firstName = document.getElementById('signupFirstName').value.trim();
    const middleName = document.getElementById('signupMiddleName').value.trim();
    const lastName = document.getElementById('signupLastName').value.trim();
    const email = document.getElementById('signupEmail').value.trim();
    const password = document.getElementById('signupPassword').value;

    let hasError = false;

    if (!firstName) {
      setFieldError('signupFirstName', 'First name is required.');
      hasError = true;
    } else if (!NAME_PATTERN.test(firstName)) {
      setFieldError('signupFirstName', 'Please enter a valid first name.');
      hasError = true;
    }
    if (middleName && !NAME_PATTERN.test(middleName)) {
      setFieldError('signupMiddleName', 'Please enter a valid middle name.');
      hasError = true;
    }
    if (!lastName) {
      setFieldError('signupLastName', 'Last name is required.');
      hasError = true;
    } else if (!NAME_PATTERN.test(lastName)) {
      setFieldError('signupLastName', 'Please enter a valid last name.');
      hasError = true;
    }
    if (!email) {
      setFieldError('signupEmail', 'Email address is required.');
      hasError = true;
    } else if (!EMAIL_PATTERN.test(email)) {
      setFieldError('signupEmail', 'Please enter a valid email address.');
      hasError = true;
    }
    const pwErr = validatePassword(password);
    if (pwErr) {
      setFieldError('signupPassword', pwErr);
      hasError = true;
    }

    if (hasError) return;

    setSubmitLoading(submitBtn, true, 'Creating account...', 'Create Account');

    try {
      const response = await fetch('/api/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ firstName, middleName, lastName, email, password }),
      });
      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        if (data.fieldErrors) {
          Object.entries(data.fieldErrors).forEach(([field, msg]) => {
            if (apiToInputId[field]) setFieldError(apiToInputId[field], msg);
          });
        }
        showAlert(alertEl, data.error || 'Could not create your account. Please try again.', 'error');
        return;
      }

      const successMessage = data.message || 'Account created successfully! Please log in.';
      sessionStorage.setItem(FLASH_MESSAGE_KEY, successMessage);
      sessionStorage.setItem(FLASH_EMAIL_KEY, data.email || email);
      showAlert(alertEl, successMessage, 'success');
      form.reset();

      setTimeout(() => {
        navigate('/login');
      }, 900);
    } catch {
      showAlert(alertEl, 'Unable to reach the server. Please try again.', 'error');
    } finally {
      setSubmitLoading(submitBtn, false, 'Creating account...', 'Create Account');
    }
  });
};

export const initAuth = () => {
  initPasswordToggles();
  initLoginForm();
  initSignupForm();
};
