/**
 * StoryGen AI — Lightweight History API SPA Router
 *
 * Internal routes under a single base URL:
 *   /        → Homepage
 *   /login   → Login
 *   /signup  → Sign Up
 *   /app     → Interactive Story Generator (protected)
 */

const ROUTE_TITLES = {
  '/': 'StoryGen AI — Turn Your Ideas Into Captivating Stories',
  '/login': 'Login — StoryGen AI',
  '/signup': 'Create Your Account — StoryGen AI',
  '/app': 'Choose Your Own Story — StoryGen AI',
};

const VALID_ROUTES = new Set(Object.keys(ROUTE_TITLES));
const routeListeners = new Set();

let currentUserCache = undefined; // undefined = unknown, null = logged out, object = user

export const normalizePath = (rawPath) => {
  if (!rawPath) return '/';
  const cleaned = rawPath.split('?')[0].split('#')[0];
  if (cleaned === '/index.html') return '/';
  if (cleaned === '/login.html') return '/login';
  if (cleaned === '/signup.html') return '/signup';
  if (cleaned === '/app.html') return '/app';
  const withoutTrailing = cleaned.length > 1 ? cleaned.replace(/\/+$/, '') : cleaned;
  return VALID_ROUTES.has(withoutTrailing) ? withoutTrailing : '/';
};

export const setCachedUser = (user) => {
  currentUserCache = user || null;
};

export const getCachedUser = () => currentUserCache;

export const checkAuthStatus = async (force = false) => {
  if (!force && currentUserCache !== undefined) {
    return currentUserCache;
  }
  try {
    const res = await fetch('/api/me', { credentials: 'same-origin' });
    if (!res.ok) {
      currentUserCache = null;
      return null;
    }
    const data = await res.json();
    currentUserCache = data?.authenticated && data.user ? data.user : null;
    return currentUserCache;
  } catch {
    currentUserCache = null;
    return null;
  }
};

export const onRouteChange = (listener) => {
  routeListeners.add(listener);
  return () => routeListeners.delete(listener);
};

const activateRouteDom = (path) => {
  document.querySelectorAll('.spa-route').forEach((section) => {
    section.classList.toggle('is-route-active', section.getAttribute('data-route') === path);
  });
  document.title = ROUTE_TITLES[path] || ROUTE_TITLES['/'];
  window.scrollTo({ top: 0, behavior: 'auto' });

  routeListeners.forEach((fn) => {
    try {
      fn(path);
    } catch {
      // Keep router resilient
    }
  });
};

export const navigate = async (targetPath, options = {}) => {
  const { replace = false, skipAuthCheck = false } = options;
  let path = normalizePath(targetPath);

  if (!skipAuthCheck && path === '/app') {
    const user = await checkAuthStatus(true);
    if (!user) {
      path = '/login';
      window.history.replaceState({ path }, '', path);
      activateRouteDom(path);
      return;
    }
  }

  if (replace) {
    window.history.replaceState({ path }, '', path);
  } else if (window.location.pathname !== path) {
    window.history.pushState({ path }, '', path);
  }

  activateRouteDom(path);
};

export const initRouter = async () => {
  // Intercept internal SPA links
  document.addEventListener('click', (event) => {
    const anchor = event.target.closest('a[data-spa-link], a[href^="/"]');
    if (!anchor) return;
    if (anchor.target === '_blank' || anchor.hasAttribute('download')) return;

    const href = anchor.getAttribute('href');
    if (!href || href.startsWith('/api/')) return;
    if (href.startsWith('http://') || href.startsWith('https://') || href.startsWith('mailto:')) return;

    event.preventDefault();
    navigate(href);
  });

  // Handle browser Back / Forward buttons
  window.addEventListener('popstate', () => {
    navigate(window.location.pathname, { replace: true });
  });

  // Initial route resolution
  const initialPath = normalizePath(window.location.pathname);
  await navigate(initialPath, { replace: true });
};
