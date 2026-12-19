// Authentication state and session helpers.
import { api, refreshSession, setAccessToken, clearAccessToken, getCsrf } from './api.js';

let currentUser = null;
const listeners = new Set();

export function getUser() { return currentUser; }
export function isLoggedIn() { return Boolean(currentUser); }
export function hasRole(...roles) { return Boolean(currentUser && roles.flat().includes(currentUser.role)); }
export function onAuthChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
function emit() { listeners.forEach((fn) => fn(currentUser)); }

export function homeForRole(role) {
  if (role === 'super_admin') return '/super';
  if (role === 'municipality_admin') return '/admin';
  if (role === 'ward_clerk' || role === 'ward_officer') return '/staff';
  return '/dashboard';
}

export function applySession(data) {
  setAccessToken(data.access_token);
  currentUser = data.user;
  if (currentUser && currentUser.preferred_language && !localStorage.getItem('sewa.lang')) {
    document.documentElement.lang = currentUser.preferred_language;
  }
  emit();
  return currentUser;
}

export async function restoreSession() {
  try {
    const data = await refreshSession();
    if (data && data.user && data.access_token) {
      setAccessToken(data.access_token);
      currentUser = data.user;
      emit();
      return currentUser;
    }
  } catch { /* treat as signed out */ }
  clearAccessToken();
  currentUser = null;
  return null;
}

/** Refresh the profile from /auth/me (keeps token). */
export async function reloadUser() {
  if (!currentUser) return null;
  try {
    currentUser = await api('/auth/me');
    emit();
    return currentUser;
  } catch { return currentUser; }
}

/** Login. Returns { requires_2fa: true } when a TOTP code is required, otherwise the user. */
export async function login(email, password, totpCode) {
  const payload = { email: email.trim(), password };
  if (totpCode) payload.totp_code = totpCode.trim();
  const data = await api('/auth/login', { method: 'POST', body: payload, auth: false, retry: false });
  if (data && data.requires_2fa) return { requires_2fa: true };
  applySession(data);
  return currentUser;
}

export async function register(payload) {
  const data = await api('/auth/register', { method: 'POST', body: payload, auth: false, retry: false });
  applySession(data);
  return currentUser;
}

export async function logout() {
  try {
    await api('/auth/logout', { method: 'POST', auth: false, retry: false, headers: { 'X-CSRF-Token': getCsrf() } });
  } catch { /* clear local state regardless */ }
  clearAccessToken();
  currentUser = null;
  emit();
}

export function clearSession() {
  clearAccessToken();
  currentUser = null;
  emit();
}

export async function changePassword(currentPassword, newPassword) {
  const result = await api('/auth/change-password', { method: 'POST', body: { current_password: currentPassword, new_password: newPassword } });
  clearSession();
  return result;
}

export function canAccess(user, roles) {
  if (!roles || roles.length === 0) return true;
  return Boolean(user && roles.includes(user.role));
}
