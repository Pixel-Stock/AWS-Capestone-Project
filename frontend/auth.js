'use strict';

// Tokens are kept only in this page's memory. The full application must establish
// its own authenticated session before private endpoints can be used.
(() => {
  const config = window.INKLING_AUTH;
  const message = document.getElementById('auth-message');
  const showError = text => { message.className = 'auth-error'; message.textContent = text; };
  const encode = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));

  async function start(signUp) {
    if (!config.domain || !config.clientId || !config.redirectUri) {
      showError('Login is not connected yet. Configure the Cognito user pool to continue.');
      return;
    }
    const verifier = random(), state = random(), nonce = random();
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
    sessionStorage.setItem('inkling-oauth', JSON.stringify({ verifier, state, nonce }));
    const url = new URL(signUp ? '/signup' : '/oauth2/authorize', config.domain);
    const params = { response_type: 'code', client_id: config.clientId, redirect_uri: config.redirectUri,
      scope: config.scopes, state, nonce, code_challenge_method: 'S256', code_challenge: encode(new Uint8Array(digest)) };
    Object.entries(params).forEach(([key, value]) => url.searchParams.set(key, value));
    window.location.assign(url);
  }
  document.getElementById('sign-in').addEventListener('click', () => start(false).catch(() => showError('Unable to start sign in.')));
  document.getElementById('sign-up').addEventListener('click', () => start(true).catch(() => showError('Unable to start account creation.')));
})();
