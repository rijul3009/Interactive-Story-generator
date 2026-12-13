/**
 * StoryGen AI — Unified Single-Page Application Entry Point
 */

import { initRouter, navigate, onRouteChange } from './router.js';
import { initAuth } from './auth.js';
import { initAppModule } from './app.js';

const initHomeInteractions = () => {
  const menuToggle = document.getElementById('menuToggle');
  const mobileNav = document.getElementById('mobile-nav');

  // Homepage Login buttons navigate internally to /login
  document.querySelectorAll('.btn-login').forEach((btn) => {
    btn.addEventListener('click', () => {
      mobileNav?.classList.remove('is-open');
      menuToggle?.setAttribute('aria-expanded', 'false');
      navigate('/login');
    });
  });

  // Hero "Get Started" navigates to /app (redirects to /login if unauthenticated)
  document.getElementById('heroGetStartedBtn')?.addEventListener('click', () => {
    navigate('/app');
  });

  // Hero "See How It Works" scrolls gently to features
  document.getElementById('heroHowBtn')?.addEventListener('click', () => {
    document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' });
  });

  if (menuToggle && mobileNav) {
    menuToggle.addEventListener('click', () => {
      const isOpen = mobileNav.classList.toggle('is-open');
      menuToggle.setAttribute('aria-expanded', String(isOpen));
    });

    mobileNav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => {
        mobileNav.classList.remove('is-open');
        menuToggle.setAttribute('aria-expanded', 'false');
      });
    });

    document.addEventListener('click', (event) => {
      if (
        mobileNav.classList.contains('is-open') &&
        !mobileNav.contains(event.target) &&
        !menuToggle.contains(event.target)
      ) {
        mobileNav.classList.remove('is-open');
        menuToggle.setAttribute('aria-expanded', 'false');
      }
    });
  }
};

const initSubtleParallax = () => {
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const heroVisual = document.getElementById('heroVisual');
  const wrap = heroVisual?.querySelector('.hero-illustration-wrap');

  if (prefersReducedMotion || !heroVisual || !wrap) return;

  let rafId = null;
  let targetX = 0;
  let targetY = 0;
  let currentX = 0;
  let currentY = 0;

  const update = () => {
    currentX += (targetX - currentX) * 0.06;
    currentY += (targetY - currentY) * 0.06;
    wrap.style.transform = `translate3d(${currentX.toFixed(2)}px, ${currentY.toFixed(2)}px, 0)`;

    if (Math.abs(targetX - currentX) > 0.05 || Math.abs(targetY - currentY) > 0.05) {
      rafId = requestAnimationFrame(update);
    } else {
      rafId = null;
    }
  };

  window.addEventListener(
    'pointermove',
    (event) => {
      if (window.location.pathname !== '/' || window.innerWidth < 960) return;
      const nx = event.clientX / window.innerWidth - 0.5;
      const ny = event.clientY / window.innerHeight - 0.5;
      targetX = nx * -10;
      targetY = ny * -6;

      if (!rafId) {
        rafId = requestAnimationFrame(update);
      }
    },
    { passive: true }
  );
};

document.addEventListener('DOMContentLoaded', async () => {
  initHomeInteractions();
  initSubtleParallax();
  initAuth();
  initAppModule();

  // Handle route activation hooks cleanly
  onRouteChange((path) => {
    if (path === '/login') {
      window.dispatchEvent(new CustomEvent('storygen:enter-login'));
    } else if (path === '/signup') {
      window.dispatchEvent(new CustomEvent('storygen:enter-signup'));
    } else if (path === '/app') {
      window.dispatchEvent(new CustomEvent('storygen:enter-app'));
    }
  });

  await initRouter();
});
