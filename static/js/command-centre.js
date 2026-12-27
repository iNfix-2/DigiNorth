document.addEventListener('DOMContentLoaded', () => {
    const sidebar = document.getElementById('command-sidebar');
    const navToggle = document.querySelector('.mobile-nav-toggle');
    const scrim = document.querySelector('.sidebar-scrim');
    const profileButton = document.querySelector('.user-profile');
    const profileDropdown = document.querySelector('.profile-dropdown');

    const paletteBackdrop = document.getElementById('command-palette');
    const palette = paletteBackdrop?.querySelector('.command-palette-shell');
    const paletteInput = document.getElementById('command-palette-input');
    const paletteStart = document.getElementById('command-palette-start');
    const paletteResults = document.getElementById('command-palette-results');
    const paletteResultsList = document.getElementById('command-palette-results-list');
    const paletteTriggers = [...document.querySelectorAll('[data-command-search-open]')];

    const searchUrl = palette?.dataset.searchUrl || '';
    const communityUrl = palette?.dataset.communityUrl || '';
    const hackathonUrl = palette?.dataset.hackathonUrl || '';
    const judgingUrl = palette?.dataset.judgingUrl || '';

    let searchTimer = null;
    let searchController = null;
    let keyboardIndex = -1;
    let lastFocusedElement = null;

    const isTypingTarget = (target) => {
        const tag = target?.tagName;
        return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable;
    };

    const closeSidebar = () => {
        sidebar?.classList.remove('is-open');
        navToggle?.setAttribute('aria-expanded', 'false');
        if (scrim) scrim.hidden = true;
        document.body.classList.remove('command-nav-open');
    };

    navToggle?.addEventListener('click', () => {
        const open = sidebar?.classList.toggle('is-open') || false;
        navToggle.setAttribute('aria-expanded', String(open));
        if (scrim) scrim.hidden = !open;
        document.body.classList.toggle('command-nav-open', open);
    });

    scrim?.addEventListener('click', closeSidebar);
    window.addEventListener('resize', () => {
        if (window.innerWidth > 920) closeSidebar();
    });

    profileButton?.addEventListener('click', (event) => {
        event.stopPropagation();
        const open = profileDropdown?.hidden ?? true;
        if (profileDropdown) profileDropdown.hidden = !open;
        profileButton.setAttribute('aria-expanded', String(open));
    });

    profileDropdown?.addEventListener('click', (event) => event.stopPropagation());

    document.addEventListener('click', () => {
        if (profileDropdown) profileDropdown.hidden = true;
        profileButton?.setAttribute('aria-expanded', 'false');
    });

    const getNavigableItems = () => [
        ...(paletteResults && !paletteResults.hidden
            ? paletteResults.querySelectorAll('[data-command-result]')
            : paletteStart?.querySelectorAll('[data-command-result]') || []),
    ];

    const clearKeyboardState = () => {
        keyboardIndex = -1;
        palette?.querySelectorAll('.is-keyboard-active').forEach((el) => el.classList.remove('is-keyboard-active'));
    };

    const focusKeyboardItem = (direction) => {
        const items = getNavigableItems();
        if (!items.length) return;
        items.forEach((item) => item.classList.remove('is-keyboard-active'));
        keyboardIndex = (keyboardIndex + direction + items.length) % items.length;
        const item = items[keyboardIndex];
        item.classList.add('is-keyboard-active');
        item.scrollIntoView({ block: 'nearest' });
    };

    const openPalette = () => {
        if (!paletteBackdrop) return;
        lastFocusedElement = document.activeElement;
        paletteBackdrop.hidden = false;
        document.body.classList.add('command-palette-open');
        closeSidebar();
        requestAnimationFrame(() => {
            paletteInput?.focus();
            paletteInput?.select();
        });
    };

    const closePalette = () => {
        if (!paletteBackdrop || paletteBackdrop.hidden) return;
        paletteBackdrop.hidden = true;
        document.body.classList.remove('command-palette-open');
        clearTimeout(searchTimer);
        searchController?.abort();
        clearKeyboardState();
        if (paletteInput) paletteInput.value = '';
        if (paletteStart) paletteStart.hidden = false;
        if (paletteResults) paletteResults.hidden = true;
        if (paletteResultsList) paletteResultsList.innerHTML = '';
        if (lastFocusedElement instanceof HTMLElement) lastFocusedElement.focus();
    };

    paletteTriggers.forEach((trigger) => trigger.addEventListener('click', openPalette));

    paletteBackdrop?.addEventListener('click', (event) => {
        if (event.target === paletteBackdrop) closePalette();
    });

    const createAvatar = (text) => {
        const avatar = document.createElement('span');
        avatar.className = 'command-result-avatar';
        avatar.textContent = (text || '?').trim().slice(0, 2).toUpperCase();
        return avatar;
    };

    const createResultLink = (result) => {
        const link = document.createElement('a');
        link.className = 'command-result-link';
        link.dataset.commandResult = '';
        link.href = result.source === 'community'
            ? `${communityUrl}?member_id=${encodeURIComponent(result.id)}`
            : `${hackathonUrl}?sub_id=${encodeURIComponent(result.id)}`;

        link.appendChild(createAvatar(result.name));

        const copy = document.createElement('span');
        const title = document.createElement('span');
        const meta = document.createElement('span');
        title.className = 'command-result-title';
        meta.className = 'command-result-meta';
        title.textContent = result.name || 'Unnamed record';
        meta.textContent = [result.email, result.label].filter(Boolean).join(' · ');
        copy.append(title, meta);
        link.appendChild(copy);

        const kind = document.createElement('span');
        kind.className = 'command-result-kind';
        kind.textContent = result.source === 'community' ? 'Community' : 'Hackathon';
        link.appendChild(kind);
        return link;
    };

    const createSearchRoute = (label, helper, href, initials) => {
        const link = document.createElement('a');
        link.className = 'command-search-route';
        link.dataset.commandResult = '';
        link.href = href;
        link.appendChild(createAvatar(initials));

        const copy = document.createElement('span');
        const title = document.createElement('span');
        const meta = document.createElement('span');
        title.className = 'command-result-title';
        meta.className = 'command-result-meta';
        title.textContent = label;
        meta.textContent = helper;
        copy.append(title, meta);
        link.appendChild(copy);

        const arrow = document.createElement('span');
        arrow.className = 'command-quick-arrow';
        arrow.textContent = '→';
        link.appendChild(arrow);
        return link;
    };

    const renderSearchResults = (query, results = [], state = 'ready') => {
        if (!paletteResultsList || !paletteResults || !paletteStart) return;
        clearKeyboardState();
        paletteStart.hidden = true;
        paletteResults.hidden = false;
        paletteResultsList.innerHTML = '';

        if (state === 'loading') {
            const loading = document.createElement('div');
            loading.className = 'command-palette-loading';
            loading.textContent = 'Searching saved records…';
            paletteResultsList.appendChild(loading);
            return;
        }

        results.forEach((result) => paletteResultsList.appendChild(createResultLink(result)));

        const encoded = encodeURIComponent(query);
        paletteResultsList.appendChild(createSearchRoute(
            `Search Hackathon for “${query}”`,
            'Find idea titles, team names and submission IDs in the full workbench.',
            `${hackathonUrl}?q=${encoded}`,
            'H'
        ));
        paletteResultsList.appendChild(createSearchRoute(
            `Search Community for “${query}”`,
            'Search member names, email addresses, locations and tech areas.',
            `${communityUrl}?q=${encoded}`,
            'C'
        ));
        paletteResultsList.appendChild(createSearchRoute(
            `Search Judging for “${query}”`,
            'Check scored ideas and review records that match this query.',
            `${judgingUrl}?q=${encoded}`,
            'J'
        ));

        if (!results.length) {
            const empty = document.createElement('div');
            empty.className = 'command-palette-empty';
            empty.textContent = 'No direct person or team match yet — use one of the full-search routes below.';
            paletteResultsList.prepend(empty);
        }
    };

    const runSearch = async (query) => {
        if (!searchUrl) return;
        searchController?.abort();
        searchController = new AbortController();
        renderSearchResults(query, [], 'loading');

        try {
            const response = await fetch(`${searchUrl}?q=${encodeURIComponent(query)}`, {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                signal: searchController.signal,
            });
            if (!response.ok) throw new Error('Search request failed');
            const data = await response.json();
            renderSearchResults(query, Array.isArray(data.results) ? data.results : []);
        } catch (error) {
            if (error.name === 'AbortError') return;
            renderSearchResults(query, []);
        }
    };

    paletteInput?.addEventListener('input', () => {
        const query = paletteInput.value.trim();
        clearTimeout(searchTimer);
        clearKeyboardState();

        if (query.length < 2) {
            searchController?.abort();
            if (paletteStart) paletteStart.hidden = false;
            if (paletteResults) paletteResults.hidden = true;
            if (paletteResultsList) paletteResultsList.innerHTML = '';
            return;
        }

        searchTimer = window.setTimeout(() => runSearch(query), 180);
    });

    paletteInput?.addEventListener('keydown', (event) => {
        if (event.key === 'ArrowDown') {
            event.preventDefault();
            focusKeyboardItem(1);
        } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            focusKeyboardItem(-1);
        } else if (event.key === 'Enter') {
            const items = getNavigableItems();
            const target = keyboardIndex >= 0 ? items[keyboardIndex] : items[0];
            if (target) {
                event.preventDefault();
                target.click();
            }
        }
    });

    document.addEventListener('keydown', (event) => {
        const commandK = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k';
        const slashSearch = event.key === '/' && !isTypingTarget(event.target);

        if (commandK || slashSearch) {
            event.preventDefault();
            openPalette();
            return;
        }

        if (event.key === 'Escape') {
            closePalette();
            closeSidebar();
            if (profileDropdown) profileDropdown.hidden = true;
            profileButton?.setAttribute('aria-expanded', 'false');
        }
    });

    document.querySelectorAll('form[data-loading-form]').forEach((form) => {
        form.addEventListener('submit', (event) => {
            const button = event.submitter || form.querySelector('button[type="submit"]');
            if (!button || button.disabled) return;
            button.disabled = true;
            button.classList.add('is-loading');
            button.dataset.originalLabel = button.textContent.trim();
            button.textContent = 'Working…';
        });
    });

    /*
     * Older submission records only store team member name/contact, not a role.
     * Do not present inferred roles or a fake email address as if they came from
     * the participant. The template remains backwards compatible; this display
     * guard replaces legacy presentation fallbacks with truthful labels.
     */
    if (document.body.classList.contains('page-hackathon')) {
        const inferredRoles = new Set(['Developer', 'Data Scientist', 'UX Designer']);
        document.querySelectorAll('.detail-body table tbody tr').forEach((row) => {
            const cells = row.querySelectorAll('td');
            if (cells.length < 3) return;
            const role = cells[0].textContent.trim();
            const contact = cells[2].textContent.trim();
            if (inferredRoles.has(role)) cells[0].textContent = 'Team member';
            if (contact === 'member@email.com') {
                cells[2].textContent = 'Not provided';
                cells[2].classList.add('is-missing-value');
            }
        });
    }
});