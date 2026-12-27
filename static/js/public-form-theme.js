(() => {
    const root = document.documentElement;
    const storageKey = 'diginorth-theme';
    const allowedPreferences = new Set(['system', 'light', 'dark']);
    const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');

    const readPreference = () => {
        try {
            const saved = window.localStorage.getItem(storageKey);
            return allowedPreferences.has(saved) ? saved : 'dark';
        } catch (error) {
            return 'dark';
        }
    };

    const resolvedTheme = (preference) => {
        if (preference === 'dark' || preference === 'light') return preference;
        return systemTheme.matches ? 'dark' : 'light';
    };

    const applyTheme = (preference, persist = false) => {
        const safePreference = allowedPreferences.has(preference) ? preference : 'system';
        const theme = resolvedTheme(safePreference);
        root.dataset.themePreference = safePreference;
        root.dataset.theme = theme;
        root.style.colorScheme = theme;

        if (persist) {
            try {
                window.localStorage.setItem(storageKey, safePreference);
            } catch (error) {
                // A blocked storage API must never prevent the form from rendering.
            }
        }

        document.querySelectorAll('[data-theme-option]').forEach((button) => {
            const selected = button.dataset.themeOption === safePreference;
            button.setAttribute('aria-pressed', String(selected));
            button.classList.toggle('is-selected', selected);
        });
    };

    // Run before styles and body content are parsed to prevent a light-to-dark flash.
    applyTheme(readPreference());

    const handleSystemChange = () => {
        if ((root.dataset.themePreference || 'dark') === 'system') {
            applyTheme('system');
        }
    };

    if (typeof systemTheme.addEventListener === 'function') {
        systemTheme.addEventListener('change', handleSystemChange);
    } else if (typeof systemTheme.addListener === 'function') {
        systemTheme.addListener(handleSystemChange);
    }

    document.addEventListener('DOMContentLoaded', () => {
        applyTheme(root.dataset.themePreference || readPreference());

        document.querySelectorAll('[data-theme-option]').forEach((button) => {
            button.addEventListener('click', () => {
                root.classList.add('dn-theme-transitioning');
                applyTheme(button.dataset.themeOption, true);
                window.setTimeout(() => root.classList.remove('dn-theme-transitioning'), 220);
            });
        });
    });
})();
