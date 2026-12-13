/**
 * StoryGen AI — Interactive Choose Your Own Story Application
 */

import { GENRES, getGenreById } from './genres.js';
import { navigate, getCachedUser, setCachedUser } from './router.js';

const STORAGE_KEY_ACTIVE_STORY = 'storygen_active_story_id';
const STORAGE_KEY_VIEW = 'storygen_active_view';
const STORAGE_KEY_CHAPTER_IDX = 'storygen_active_chapter_idx';

const state = {
  user: null,
  selectedGenre: null,
  customization: {
    length: 'Medium',
    difficulty: 'Normal',
    tone: 'Suspenseful',
    choicesCount: 3,
  },
  currentStory: null,
  viewingChapterIndex: 0,
  aiConfigured: false,
  aiStatus: null,
  aiConfigProvider: 'gemini',
  isBusy: false,
};

let toastTimer = null;

const $ = (id) => document.getElementById(id);

const showToast = (message, isError = false) => {
  const toast = $('toast');
  if (!toast) return;
  toast.textContent = message;
  toast.classList.toggle('toast--error', isError);
  toast.classList.add('is-visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('is-visible'), 3600);
};

const setLoading = (visible, title = 'Crafting your story...', subtitle = 'Weaving your world, characters, and choices together.') => {
  const overlay = $('loadingOverlay');
  if (!overlay) return;
  $('loadingTitle').textContent = title;
  $('loadingSubtitle').textContent = subtitle;
  overlay.classList.toggle('is-visible', visible);
  state.isBusy = visible;
};

const persistReaderPosition = (viewName) => {
  try {
    sessionStorage.setItem(STORAGE_KEY_VIEW, viewName);
    if (state.currentStory?.id) {
      sessionStorage.setItem(STORAGE_KEY_ACTIVE_STORY, String(state.currentStory.id));
      sessionStorage.setItem(STORAGE_KEY_CHAPTER_IDX, String(state.viewingChapterIndex));
    }
  } catch {
    // Ignore storage errors
  }
};

const updateResumeButton = () => {
  const resumeBtn = $('resumeStoryNavBtn');
  if (!resumeBtn) return;
  resumeBtn.classList.toggle('is-visible', Boolean(state.currentStory));
};

const switchView = (viewName) => {
  document.querySelectorAll('.app-view').forEach((el) => {
    el.classList.toggle('is-active', el.id === `view-${viewName}`);
  });
  document.querySelectorAll('.app-nav-btn').forEach((btn) => {
    const target = btn.getAttribute('data-nav');
    const active =
      target === viewName ||
      (target === 'genres' && viewName === 'customize');
    btn.classList.toggle('is-active', active);
  });
  updateResumeButton();
  persistReaderPosition(viewName);
  window.scrollTo({ top: 0, behavior: 'smooth' });
};

const escapeHtml = (text) => {
  const div = document.createElement('div');
  div.textContent = String(text ?? '');
  return div.innerHTML;
};

const formatDate = (isoString) => {
  if (!isoString) return 'Recently';
  try {
    return new Date(isoString).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return 'Recently';
  }
};

const apiFetch = async (url, options = {}) => {
  const response = await fetch(url, {
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && url !== '/api/me') {
    setCachedUser(null);
    showToast('Your session expired. Please log in again.', true);
    navigate('/login', { replace: true });
    throw new Error('Session expired. Please log in again.');
  }
  if (!response.ok) {
    const err = new Error(data.error || 'Something went wrong. Please try again.');
    err.status = response.status;
    err.fieldErrors = data.fieldErrors || {};
    throw err;
  }
  return data;
};

/* ---------- Genre Grid ---------- */
const renderGenres = () => {
  const grid = $('genreGrid');
  if (!grid) return;

  grid.innerHTML = GENRES.map((genre) => {
    const selected = state.selectedGenre === genre.id;
    return `
      <article class="genre-card ${selected ? 'is-selected' : ''}" data-genre="${escapeHtml(genre.id)}" tabindex="0" role="button" aria-pressed="${selected}">
        <div class="genre-media">
          <img src="${genre.image}" alt="${escapeHtml(genre.id)}" loading="lazy" />
          <span class="genre-check-badge" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="20 6 9 17 4 12" />
            </svg>
          </span>
        </div>
        <div class="genre-body">
          <h3 class="genre-title">${escapeHtml(genre.id)}</h3>
          <p class="genre-desc">${escapeHtml(genre.description)}</p>
          <button type="button" class="genre-select-btn" data-select-genre="${escapeHtml(genre.id)}">
            ${selected ? 'Selected' : 'Select Genre'}
          </button>
        </div>
      </article>
    `;
  }).join('');

  grid.querySelectorAll('.genre-card').forEach((card) => {
    const select = () => {
      state.selectedGenre = card.getAttribute('data-genre');
      renderGenres();
      updateGenreSummary();
    };
    card.addEventListener('click', select);
    card.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        select();
      }
    });
  });

  updateGenreSummary();
};

const updateGenreSummary = () => {
  const summary = $('selectedGenreSummary');
  const continueBtn = $('continueToCustomizeBtn');
  if (!summary || !continueBtn) return;

  if (state.selectedGenre) {
    summary.innerHTML = `Selected genre: <strong>${escapeHtml(state.selectedGenre)}</strong>`;
    continueBtn.disabled = false;
  } else {
    summary.textContent = 'Select a genre above to continue.';
    continueBtn.disabled = true;
  }
};

const openCustomizeView = () => {
  if (!state.selectedGenre) {
    showToast('Please select a genre first.', true);
    return;
  }
  const genreMeta = getGenreById(state.selectedGenre);
  $('customGenreImg').src = genreMeta.image;
  $('customGenreImg').alt = genreMeta.id;
  $('customGenreName').textContent = genreMeta.id;

  const charInput = $('characterName');
  if (charInput && !charInput.value && state.user?.firstName) {
    charInput.value = state.user.firstName;
  }
  switchView('customize');
};

/* ---------- Customization Option Pills ---------- */
const initOptionPills = () => {
  document.querySelectorAll('.option-pills').forEach((groupEl) => {
    const groupKey = groupEl.getAttribute('data-group');
    groupEl.querySelectorAll('.option-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        groupEl.querySelectorAll('.option-pill').forEach((p) => p.classList.remove('is-active'));
        pill.classList.add('is-active');
        const val = pill.getAttribute('data-value');
        state.customization[groupKey] = groupKey === 'choicesCount' ? Number(val) : val;
      });
    });
  });
};

/* ---------- Title Suggestion ---------- */
const handleSuggestTitle = async () => {
  const btn = $('suggestTitleBtn');
  const label = $('suggestTitleLabel');
  if (!state.selectedGenre) return;

  btn.disabled = true;
  label.textContent = 'Suggesting...';
  try {
    const data = await apiFetch('/api/ai/suggest-title', {
      method: 'POST',
      body: JSON.stringify({
        genre: state.selectedGenre,
        tone: state.customization.tone,
        characterName: $('characterName').value.trim(),
      }),
    });
    if (data.title) {
      $('storyTitle').value = data.title;
      setInlineError('storyTitle', '');
      showToast('AI suggested a title for your story!');
    }
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    label.textContent = 'Suggest with AI';
  }
};

const setInlineError = (id, message) => {
  const input = $(id);
  const errEl = $(`${id}Error`);
  if (input) input.classList.toggle('has-error', Boolean(message));
  if (errEl) {
    errEl.textContent = message || '';
    errEl.classList.toggle('is-visible', Boolean(message));
  }
};

/* ---------- Story Creation ---------- */
const handleCreateStory = async (event) => {
  event.preventDefault();
  if (state.isBusy) return;

  setInlineError('characterName', '');
  setInlineError('storyTitle', '');

  const characterName = $('characterName').value.trim();
  const title = $('storyTitle').value.trim();
  let invalid = false;

  if (!characterName) {
    setInlineError('characterName', 'Please enter your character name.');
    invalid = true;
  }
  if (!title) {
    setInlineError('storyTitle', 'Please enter a story title or click Suggest with AI.');
    invalid = true;
  }
  if (invalid) return;

  setLoading(
    true,
    'Creating your adventure...',
    `Building your ${state.selectedGenre.toLowerCase()} world for ${characterName}.`
  );

  try {
    const data = await apiFetch('/api/stories', {
      method: 'POST',
      body: JSON.stringify({
        title,
        genre: state.selectedGenre,
        characterName,
        length: state.customization.length,
        difficulty: state.customization.difficulty,
        tone: state.customization.tone,
        choicesCount: state.customization.choicesCount,
      }),
    });

    state.currentStory = data.story;
    state.viewingChapterIndex = Math.max(0, data.story.chapters.length - 1);
    renderReader();
    switchView('reader');
    showToast('Your adventure begins!');
  } catch (err) {
    if (err.fieldErrors?.characterName) setInlineError('characterName', err.fieldErrors.characterName);
    if (err.fieldErrors?.title) setInlineError('storyTitle', err.fieldErrors.title);
    showToast(err.message, true);
    if (err.status === 503) openAiConfigModal();
  } finally {
    setLoading(false);
  }
};

/* ---------- Reader Rendering ---------- */
const renderReader = () => {
  const story = state.currentStory;
  if (!story || !story.chapters?.length) return;

  const genreMeta = getGenreById(story.genre);
  const totalChapters = story.chapters.length;
  const idx = Math.min(Math.max(0, state.viewingChapterIndex), totalChapters - 1);
  state.viewingChapterIndex = idx;
  const chapter = story.chapters[idx];
  const isLatest = idx === totalChapters - 1;
  const isCompleted = story.state?.isCompleted || story.status === 'completed';

  $('readerBannerImg').src = genreMeta.image;
  $('readerBannerImg').alt = story.genre;
  $('readerGenreBadge').textContent = story.genre;
  $('readerChapterBadge').textContent = `Chapter ${String(chapter.chapterNumber).padStart(2, '0')}`;
  $('readerProgressBadge').textContent = `${story.state?.progressPercent ?? 15}% Complete`;
  $('readerStatusBadge').textContent = isCompleted ? 'Completed' : 'In Progress';
  $('readerStoryTitle').textContent = story.title;
  $('readerProgressFill').style.width = `${story.state?.progressPercent ?? 15}%`;

  $('chapterNumberLabel').textContent = `Chapter ${String(chapter.chapterNumber).padStart(2, '0')} of ${String(totalChapters).padStart(2, '0')}`;
  $('chapterTitle').textContent = chapter.chapterTitle;

  const paragraphs = String(chapter.content || '')
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
  $('storyProse').innerHTML = paragraphs.map((p) => `<p>${escapeHtml(p).replace(/\n/g, '<br />')}</p>`).join('');

  const pastChoiceEl = $('pastChoiceNote');
  if (chapter.selectedChoice) {
    pastChoiceEl.style.display = 'block';
    pastChoiceEl.innerHTML = `Your decision: <strong>${escapeHtml(chapter.selectedChoice)}</strong>`;
  } else {
    pastChoiceEl.style.display = 'none';
  }

  const choicesSection = $('choicesSection');
  const choicesList = $('choicesList');
  const endingPanel = $('endingPanel');

  if (isLatest && isCompleted) {
    choicesSection.style.display = 'none';
    endingPanel.style.display = 'block';
    $('endingTypeBadge').textContent = story.state?.endingType || 'Story Ending';
  } else if (isLatest && !isCompleted && chapter.choices?.length) {
    endingPanel.style.display = 'none';
    choicesSection.style.display = 'block';
    choicesList.innerHTML = chapter.choices
      .map(
        (c) => `
        <button type="button" class="choice-btn" data-choice-id="${escapeHtml(c.id)}">
          <span class="choice-letter">${escapeHtml(c.id)}</span>
          <span class="choice-text">
            <span class="choice-label">${escapeHtml(c.label)}</span>
            ${c.hint ? `<span class="choice-hint">${escapeHtml(c.hint)}</span>` : ''}
          </span>
        </button>
      `
      )
      .join('');
    choicesList.querySelectorAll('.choice-btn').forEach((btn) => {
      btn.addEventListener('click', () => handleChooseOption(btn.getAttribute('data-choice-id')));
    });
  } else {
    choicesSection.style.display = 'none';
    endingPanel.style.display = 'none';
  }

  // Controls state
  $('prevChapterBtn').disabled = idx === 0;
  $('nextChapterBtn').disabled = isLatest;
  $('endStoryBtn').disabled = isCompleted;
  $('endStoryBtn').style.display = isCompleted ? 'none' : 'inline-flex';
};

/* ---------- Branching Decision Submission ---------- */
const handleChooseOption = async (choiceId) => {
  if (state.isBusy || !state.currentStory) return;
  setLoading(
    true,
    'Writing your next chapter...',
    `Following Option ${choiceId} and adapting the story to your choice.`
  );
  try {
    const data = await apiFetch(`/api/stories/${state.currentStory.id}/choose`, {
      method: 'POST',
      body: JSON.stringify({ choiceId }),
    });
    state.currentStory = data.story;
    state.viewingChapterIndex = data.story.chapters.length - 1;
    renderReader();
    window.scrollTo({ top: 0, behavior: 'smooth' });
    if (data.story.state?.isCompleted) {
      showToast(`Story concluded: ${data.story.state.endingType || 'Ending reached'}!`);
    }
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setLoading(false);
  }
};

/* ---------- End / Restart / Save ---------- */
const openEndModal = () => $('endStoryModal').classList.add('is-open');
const closeEndModal = () => $('endStoryModal').classList.remove('is-open');

const handleConfirmEndStory = async () => {
  closeEndModal();
  if (state.isBusy || !state.currentStory) return;
  setLoading(
    true,
    'Preparing your ending...',
    'Bringing together every clue, choice, and character arc.'
  );
  try {
    const data = await apiFetch(`/api/stories/${state.currentStory.id}/end`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    state.currentStory = data.story;
    state.viewingChapterIndex = data.story.chapters.length - 1;
    renderReader();
    window.scrollTo({ top: 0, behavior: 'smooth' });
    showToast(`Story completed: ${data.story.state?.endingType || 'Ending'}`);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setLoading(false);
  }
};

const handleRestartStory = async () => {
  if (!state.currentStory || state.isBusy) return;
  if (!window.confirm('Restart this story from Chapter 01? Subsequent chapters will be cleared so you can choose a new path.')) {
    return;
  }
  try {
    const data = await apiFetch(`/api/stories/${state.currentStory.id}/restart`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    state.currentStory = data.story;
    state.viewingChapterIndex = 0;
    renderReader();
    showToast('Story restarted from Chapter 01.');
  } catch (err) {
    showToast(err.message, true);
  }
};

const handleSaveStory = async () => {
  if (!state.currentStory) return;
  try {
    const data = await apiFetch(`/api/stories/${state.currentStory.id}/save`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    showToast(data.message || 'Story progress saved.');
  } catch (err) {
    showToast(err.message, true);
  }
};

/* ---------- Story History ---------- */
const loadHistory = async () => {
  const container = $('historyContainer');
  if (!container) return;
  container.innerHTML = '<p style="text-align:center;color:var(--ink-muted);">Loading your stories...</p>';

  try {
    const data = await apiFetch('/api/stories');
    const stories = data.stories || [];
    if (!stories.length) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>No stories yet</h3>
          <p>Start your first Choose Your Own Story adventure and it will automatically be saved here.</p>
          <button type="button" class="btn btn-primary" id="emptyStartBtn">Start Your Adventure</button>
        </div>
      `;
      $('emptyStartBtn')?.addEventListener('click', () => {
        renderGenres();
        switchView('genres');
      });
      return;
    }

    container.innerHTML = `
      <div class="history-grid">
        ${stories
          .map((s) => {
            const genreMeta = getGenreById(s.genre);
            const completed = s.status === 'completed';
            return `
              <article class="history-card">
                <div class="history-media">
                  <img src="${genreMeta.image}" alt="${escapeHtml(s.genre)}" loading="lazy" />
                  <span class="status-pill ${completed ? 'status-pill--completed' : 'status-pill--progress'}">
                    ${completed ? 'Completed' : 'In Progress'}
                  </span>
                </div>
                <div class="history-body">
                  <div class="history-genre">${escapeHtml(s.genre)}</div>
                  <h3 class="history-title">${escapeHtml(s.title)}</h3>
                  <div class="history-meta">
                    <span>Created: ${formatDate(s.createdAt)}</span>
                    <span>Last Chapter: Chapter ${String(s.lastChapter || 1).padStart(2, '0')}</span>
                    ${s.endingType ? `<span>Ending: ${escapeHtml(s.endingType)}</span>` : ''}
                  </div>
                  <div class="history-actions">
                    <button type="button" class="btn btn-primary" data-open-story="${s.id}">
                      ${completed ? 'View Story' : 'Continue Reading'}
                    </button>
                    <button type="button" class="btn btn-secondary" data-delete-story="${s.id}" aria-label="Delete story">
                      Delete
                    </button>
                  </div>
                </div>
              </article>
            `;
          })
          .join('')}
      </div>
    `;

    container.querySelectorAll('[data-open-story]').forEach((btn) => {
      btn.addEventListener('click', () => openStoryById(btn.getAttribute('data-open-story')));
    });

    container.querySelectorAll('[data-delete-story]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const id = btn.getAttribute('data-delete-story');
        if (!window.confirm('Delete this saved story permanently?')) return;
        try {
          await apiFetch(`/api/stories/${id}`, { method: 'DELETE' });
          showToast('Story deleted.');
          loadHistory();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`;
  }
};

const openStoryById = async (storyId) => {
  setLoading(true, 'Opening your story...', 'Loading saved chapters and choices.');
  try {
    const data = await apiFetch(`/api/stories/${storyId}`);
    state.currentStory = data.story;
    state.viewingChapterIndex = Math.max(0, data.story.chapters.length - 1);
    renderReader();
    switchView('reader');
  } catch (err) {
    showToast(err.message, true);
  } finally {
    setLoading(false);
  }
};

/* ---------- In-Browser AI Configuration Modal ---------- */
const applyAiStatus = (aiData) => {
  state.aiStatus = aiData;
  state.aiConfigured = Boolean(aiData?.configured);

  const banner = $('aiNoticeBanner');
  const statusBtn = $('aiSettingsBtn');
  const statusLabel = $('aiStatusLabel');

  banner?.classList.toggle('is-visible', !state.aiConfigured);
  statusBtn?.classList.toggle('is-ready', state.aiConfigured);

  if (statusLabel) {
    if (state.aiConfigured) {
      const name = aiData.provider === 'openai' ? 'OpenAI' : 'Gemini';
      statusLabel.textContent = `${name} Ready`;
    } else {
      statusLabel.textContent = 'AI Setup';
    }
  }
};

const openAiConfigModal = () => {
  const modal = $('aiConfigModal');
  const hint = $('aiKeyHintLabel');
  const modelInput = $('aiModelInput');
  const keyInput = $('aiApiKeyInput');
  setInlineError('aiApiKey', '');

  if (state.aiStatus?.provider) {
    state.aiConfigProvider = state.aiStatus.provider;
  }
  document.querySelectorAll('[data-ai-provider]').forEach((btn) => {
    btn.classList.toggle('is-active', btn.getAttribute('data-ai-provider') === state.aiConfigProvider);
  });

  if (hint) {
    hint.textContent = state.aiStatus?.keyHint ? `Current: ${state.aiStatus.keyHint}` : '';
  }
  if (modelInput) {
    modelInput.placeholder = state.aiConfigProvider === 'openai' ? 'gpt-4o-mini' : 'gemini-2.5-flash';
    modelInput.value = state.aiStatus?.provider === state.aiConfigProvider ? (state.aiStatus.model || '') : '';
  }
  if (keyInput) keyInput.value = '';
  modal?.classList.add('is-open');
};

const closeAiConfigModal = () => {
  $('aiConfigModal')?.classList.remove('is-open');
};

const initAiConfigModal = () => {
  $('aiSettingsBtn')?.addEventListener('click', openAiConfigModal);
  $('bannerConfigureAiBtn')?.addEventListener('click', openAiConfigModal);
  $('cancelAiConfigBtn')?.addEventListener('click', closeAiConfigModal);
  $('aiConfigModal')?.addEventListener('click', (e) => {
    if (e.target === $('aiConfigModal')) closeAiConfigModal();
  });

  document.querySelectorAll('[data-ai-provider]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.aiConfigProvider = btn.getAttribute('data-ai-provider');
      document.querySelectorAll('[data-ai-provider]').forEach((b) => {
        b.classList.toggle('is-active', b === btn);
      });
      const modelInput = $('aiModelInput');
      if (modelInput) {
        modelInput.placeholder = state.aiConfigProvider === 'openai' ? 'gpt-4o-mini' : 'gemini-2.5-flash';
      }
    });
  });

  $('aiConfigForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    setInlineError('aiApiKey', '');

    const apiKey = $('aiApiKeyInput').value.trim();
    const model = $('aiModelInput').value.trim();
    const saveBtn = $('saveAiConfigBtn');

    if (apiKey.length < 10) {
      setInlineError('aiApiKey', 'Please paste a valid API key.');
      return;
    }

    saveBtn.disabled = true;
    saveBtn.textContent = 'Saving...';
    try {
      const data = await apiFetch('/api/ai/configure', {
        method: 'POST',
        body: JSON.stringify({
          provider: state.aiConfigProvider,
          apiKey,
          model,
        }),
      });
      applyAiStatus(data.status);
      closeAiConfigModal();
      showToast(data.message || 'AI provider connected!');
    } catch (err) {
      setInlineError('aiApiKey', err.message);
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = 'Save & Activate';
    }
  });
};

let appBound = false;

const syncAppUserAndData = async () => {
  const user = getCachedUser();
  if (!user) {
    navigate('/login', { replace: true });
    return;
  }

  state.user = user;
  const initials = `${(user.firstName || '').charAt(0)}${(user.lastName || '').charAt(0)}`.toUpperCase() || 'SG';
  $('userAvatar').textContent = initials;
  $('userNameText').textContent = user.firstName || user.fullName;

  // Check whether an AI API key is configured on the server
  try {
    const aiRes = await fetch('/api/ai/status', { credentials: 'same-origin' });
    if (aiRes.ok) {
      const aiData = await aiRes.json();
      applyAiStatus(aiData);
    }
  } catch {
    // Non-fatal
  }

  // Restore active story & reading position seamlessly across refreshes
  const savedStoryId = sessionStorage.getItem(STORAGE_KEY_ACTIVE_STORY);
  const savedView = sessionStorage.getItem(STORAGE_KEY_VIEW);
  const savedIdx = Number(sessionStorage.getItem(STORAGE_KEY_CHAPTER_IDX) || 0);
  if (savedStoryId && !state.currentStory) {
    try {
      const data = await apiFetch(`/api/stories/${savedStoryId}`);
      state.currentStory = data.story;
      state.viewingChapterIndex = Math.min(Math.max(0, savedIdx), Math.max(0, data.story.chapters.length - 1));
      renderReader();
      updateResumeButton();
      if (savedView === 'reader') {
        switchView('reader');
      } else if (savedView === 'history') {
        loadHistory();
        switchView('history');
      }
    } catch {
      sessionStorage.removeItem(STORAGE_KEY_ACTIVE_STORY);
      sessionStorage.removeItem(STORAGE_KEY_CHAPTER_IDX);
    }
  }
};

export const initAppModule = () => {
  if (appBound) return;
  appBound = true;

  initAiConfigModal();
  initOptionPills();
  renderGenres();

  // Wire navigation
  document.querySelectorAll('.app-nav-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.getAttribute('data-nav');
      if (target === 'genres') renderGenres();
      if (target === 'history') loadHistory();
      switchView(target);
    });
  });

  $('startAdventureBtn')?.addEventListener('click', () => {
    renderGenres();
    switchView('genres');
  });

  $('openHistoryBtn')?.addEventListener('click', () => {
    loadHistory();
    switchView('history');
  });

  $('continueToCustomizeBtn')?.addEventListener('click', openCustomizeView);
  $('changeGenreBtn')?.addEventListener('click', () => {
    renderGenres();
    switchView('genres');
  });

  $('suggestTitleBtn')?.addEventListener('click', handleSuggestTitle);
  $('customizeForm')?.addEventListener('submit', handleCreateStory);

  $('prevChapterBtn')?.addEventListener('click', () => {
    if (state.viewingChapterIndex > 0) {
      state.viewingChapterIndex -= 1;
      renderReader();
      persistReaderPosition('reader');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  });

  $('nextChapterBtn')?.addEventListener('click', () => {
    if (state.currentStory && state.viewingChapterIndex < state.currentStory.chapters.length - 1) {
      state.viewingChapterIndex += 1;
      renderReader();
      persistReaderPosition('reader');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  });

  $('saveStoryBtn')?.addEventListener('click', handleSaveStory);
  $('restartStoryBtn')?.addEventListener('click', handleRestartStory);
  $('endStoryBtn')?.addEventListener('click', openEndModal);
  $('cancelEndBtn')?.addEventListener('click', closeEndModal);
  $('confirmEndBtn')?.addEventListener('click', handleConfirmEndStory);
  $('endingNewStoryBtn')?.addEventListener('click', () => {
    renderGenres();
    switchView('genres');
  });
  $('endingRestartBtn')?.addEventListener('click', handleRestartStory);
  $('endingHistoryBtn')?.addEventListener('click', () => {
    loadHistory();
    switchView('history');
  });

  $('appLogoutBtn')?.addEventListener('click', async () => {
    try {
      await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' });
    } catch {
      // Redirect anyway
    }
    state.currentStory = null;
    state.user = null;
    sessionStorage.removeItem(STORAGE_KEY_ACTIVE_STORY);
    sessionStorage.removeItem(STORAGE_KEY_VIEW);
    sessionStorage.removeItem(STORAGE_KEY_CHAPTER_IDX);
    setCachedUser(null);
    updateResumeButton();
    navigate('/login', { replace: true });
  });

  $('endStoryModal')?.addEventListener('click', (e) => {
    if (e.target === $('endStoryModal')) closeEndModal();
  });

  window.addEventListener('storygen:enter-app', syncAppUserAndData);
};
