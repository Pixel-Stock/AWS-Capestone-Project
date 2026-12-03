'use strict';
(() => {
  const screen = document.getElementById('welcome');
  const message = document.getElementById('welcome-message');
  const config = window.INKLING_AUTH;
  const accountButton = document.getElementById('account-button');
  let accessToken = null;
  window.getInklingAccessToken = () => accessToken;
  if (sessionStorage.getItem('inkling-guest') === 'yes') screen.hidden = true;
  document.getElementById('welcome-guest').addEventListener('click', () => {
    sessionStorage.setItem('inkling-guest', 'yes');
    screen.hidden = true;
  });
  accountButton.addEventListener('click', () => {
    if (accessToken) {
      accessToken = null;
      window.dispatchEvent(new Event('inkling-account-change'));
      screen.hidden = false;
      accountButton.textContent = 'Account';
      const url = new URL('/logout', config.domain);
      url.searchParams.set('client_id', config.clientId);
      url.searchParams.set('logout_uri', config.redirectUri);
      window.location.assign(url);
      return;
    }
    sessionStorage.removeItem('inkling-guest');
    screen.hidden = false;
  });
  async function completeSignIn() {
    const query = new URLSearchParams(location.search);
    if (!query.has('code') && !query.has('error')) return;
    history.replaceState(null, '', location.pathname);
    let saved;
    try { saved = JSON.parse(sessionStorage.getItem('inkling-oauth')); } catch (_) { saved = null; }
    sessionStorage.removeItem('inkling-oauth');
    if (query.has('error') || !saved || !query.get('code') || query.get('state') !== saved.state) {
      throw new Error('Sign-in could not be verified. Please try again.');
    }
    const endpoint = new URL('/oauth2/token', config.domain);
    const response = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ grant_type: 'authorization_code', client_id: config.clientId,
        code: query.get('code'), redirect_uri: config.redirectUri, code_verifier: saved.verifier }) });
    if (!response.ok) throw new Error('Sign-in could not be completed. Please try again.');
    const tokens = await response.json();
    if (!tokens.access_token) throw new Error('Sign-in could not be completed. Please try again.');
    const userResponse = await fetch(new URL('/oauth2/userInfo', config.domain), { headers: { Authorization: `Bearer ${tokens.access_token}` } });
    if (!userResponse.ok) throw new Error('Unable to verify your account. Please try again.');
    const user = await userResponse.json();
    if (!user.sub) throw new Error('Unable to verify your account. Please try again.');
    accessToken = tokens.access_token;
    window.dispatchEvent(new Event('inkling-account-change'));
    sessionStorage.removeItem('inkling-guest');
    accountButton.textContent = 'Sign out';
    screen.hidden = true;
  }
  completeSignIn().catch(error => { screen.hidden = false; message.textContent = error.message; });
  async function signIn(signUp) {
    if (!config.domain || !config.clientId || !config.redirectUri) {
      message.textContent = 'Account sign-in is being set up. You can continue as a guest.';
      return;
    }
    const encode = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));
    const verifier = random(), state = random(), nonce = random();
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
    sessionStorage.setItem('inkling-oauth', JSON.stringify({ verifier, state, nonce }));
    const url = new URL(signUp ? '/signup' : '/oauth2/authorize', config.domain);
    const params = { response_type: 'code', client_id: config.clientId, redirect_uri: config.redirectUri,
      scope: config.scopes, state, nonce, code_challenge_method: 'S256', code_challenge: encode(new Uint8Array(digest)) };
    Object.entries(params).forEach(([key, value]) => url.searchParams.set(key, value));
    window.location.assign(url);
  }
  document.getElementById('welcome-sign-in').addEventListener('click', () => signIn(false).catch(() => { message.textContent = 'Unable to start sign in.'; }));
  document.getElementById('welcome-sign-up').addEventListener('click', () => signIn(true).catch(() => { message.textContent = 'Unable to start account creation.'; }));
})();
