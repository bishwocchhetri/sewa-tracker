// Minimal History-API router with pattern matching, query parsing and link interception.
export function compile(pattern) {
  const names = [];
  const regex = new RegExp(`^${pattern.replace(/\/+$/, '') || '/'}$`.replace(/:([A-Za-z_][A-Za-z0-9_]*)/g, (_, name) => {
    names.push(name);
    return '([^/]+)';
  }).replace(/\//g, '\\/'));
  return { regex, names };
}

export function matchRoute(routes, pathname) {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, '') : '/';
  for (const route of routes) {
    const compiled = route.__compiled || (route.__compiled = compile(route.path));
    const match = compiled.regex.exec(path);
    if (!match) continue;
    const params = {};
    compiled.names.forEach((name, index) => { params[name] = decodeURIComponent(match[index + 1]); });
    return { route, params };
  }
  return null;
}

export function navigate(path, { replace = false, state = {} } = {}) {
  const url = new URL(path, window.location.origin);
  const target = `${url.pathname}${url.search}${url.hash}`;
  if (replace) window.history.replaceState(state, '', target);
  else if (target !== `${window.location.pathname}${window.location.search}`) window.history.pushState(state, '', target);
  window.dispatchEvent(new PopStateEvent('popstate', { state }));
}

export function currentPath() { return window.location.pathname; }
export function currentQuery() { return new URLSearchParams(window.location.search); }
export function updateQuery(params, { replace = true } = {}) {
  const url = new URL(window.location.href);
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  });
  const target = `${url.pathname}${url.search}`;
  if (replace) window.history.replaceState({}, '', target);
  else window.history.pushState({}, '', target);
}

/** Intercept clicks on [data-link] anchors so the SPA handles navigation. */
export function installLinkInterceptor() {
  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const anchor = event.target.closest && event.target.closest('a[href]');
    if (!anchor) return;
    if (anchor.target && anchor.target !== '_self') return;
    if (anchor.hasAttribute('download')) return;
    const href = anchor.getAttribute('href');
    if (!href || href.startsWith('http') || href.startsWith('mailto:') || href.startsWith('tel:') || href.startsWith('#')) return;
    if (anchor.dataset.native !== undefined) return;
    // Files and API downloads must go through the browser/auth download helper.
    if (/\.(pdf|csv|xlsx|png|jpg|jpeg|zip)$/i.test(href) || href.startsWith('/api/')) return;
    event.preventDefault();
    if (href === `${window.location.pathname}${window.location.search}`) return;
    navigate(href);
    window.scrollTo({ top: 0, behavior: 'instant' });
  });
}
