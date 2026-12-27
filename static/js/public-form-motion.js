(() => {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const stateSets = {
        community: ['identity.capture()', 'stack.detect()', 'path.define()', 'network.connect()', 'community.ready()'],
        hackathon: ['builder.identify()', 'team.compose()', 'idea.compile()', 'build.plan()', 'project.submit()'],
    };

    const getBuild = (scope) => document.querySelector(`[data-dn-build="${scope}"]`);

    const updateBuild = (scope, step) => {
        const build = getBuild(scope);
        if (!build || !stateSets[scope]) return;

        const safeStep = Math.max(0, Math.min(step, stateSets[scope].length - 1));
        build.style.setProperty('--dn-step-progress', `${((safeStep + 1) / stateSets[scope].length) * 100}%`);
        build.querySelectorAll('.build-node').forEach((node, index) => {
            node.classList.toggle('is-active', index <= Math.min(safeStep, 3));
        });

        document.querySelectorAll('[data-dn-system-state]').forEach((status) => {
            if (status.dataset.dnSystemState === scope) status.textContent = stateSets[scope][safeStep];
        });

        document.body.classList.remove('dn-step-transitioning');
        if (!reduceMotion) {
            void document.body.offsetWidth;
            document.body.classList.add('dn-step-transitioning');
            window.setTimeout(() => document.body.classList.remove('dn-step-transitioning'), 360);
        }
    };

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-dn-build]').forEach((build) => {
            if (reduceMotion) {
                build.classList.add('is-ready');
                return;
            }
            window.requestAnimationFrame(() => build.classList.add('is-initializing'));
            window.setTimeout(() => {
                build.classList.remove('is-initializing');
                build.classList.add('is-ready');
            }, 1150);
        });
    });

    document.addEventListener('diginorth:form-step', (event) => {
        const { scope, step } = event.detail || {};
        if (scope && Number.isInteger(step)) updateBuild(scope, step);
    });

    document.addEventListener('diginorth:form-success', (event) => {
        const { scope } = event.detail || {};
        const build = getBuild(scope);
        document.body.classList.add('dn-form-complete');
        if (build) {
            build.style.setProperty('--dn-step-progress', '100%');
            build.querySelectorAll('.build-node').forEach((node) => node.classList.add('is-active'));
        }
    });
})();
