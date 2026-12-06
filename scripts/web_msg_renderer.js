
// ==UserScript==
// @name         CyberMiyako - Persona Avatar
// @namespace    persona-avatar.local
// @version      1.0.0
// @description  Add a fixed avatar to CyberMiyako replies
// @match        https://chatgpt.com/*
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_addStyle
// @grant        GM_registerMenuCommand
// @run-at       document-idle
// @noframes
// ==/UserScript==

(function () {
    'use strict';

    // ==========================================
    // 1. Project configuration
    // ==========================================

    const PROJECT_IDS = [
        'g-p-3c7e117319e0819196f3fe3e2ccbb048',
        'g-p-6b1472f2940081919e015e83bee27652'
    ];

    const DISPLAY_NAME = 'Miyako';

    const MESSAGE_SELECTOR =
        '[data-message-author-role="assistant"]';

    const AVATAR_CLASS = 'cm-avatar-label';

    let enabled = GM_getValue('enabled', true);
    let avatar = GM_getValue('avatar', '');
    let size = GM_getValue('avatarSize', 56);

    // ==========================================
    // 2. Project detection
    // ==========================================

    function isTargetProject() {
        const parts = window.location.pathname.split('/');

        return PROJECT_IDS.some(projectId =>
            parts.some(part =>
                part === projectId ||
                part.startsWith(projectId + '-')
            )
        );
    }

    // ==========================================
    // 3. Visual styling
    // ==========================================

    GM_addStyle(`
        .cm-avatar-label {
            position: absolute;
            top: 0;
            left: calc(-1 * var(--cm-size) - 16px);
            width: var(--cm-size);
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 4px;
            pointer-events: none;
        }

        .cm-avatar-label img {
            width: var(--cm-size);
            height: var(--cm-size);
            border-radius: 50%;
            object-fit: cover;
            display: block;
        }

        .cm-avatar-name {
            font-size: 11px;
            font-weight: 600;
            text-align: center;
            overflow-wrap: anywhere;
        }

        .cm-avatar-disclosure {
            font-size: 9px;
            opacity: 0.65;
            text-align: center;
        }

        .cm-message {
            position: relative !important;
            min-height: calc(var(--cm-size) + 32px);
        }

        @media (max-width: 900px) {
            .cm-avatar-label {
                position: static;
                width: auto;
                flex-direction: row;
                justify-content: flex-start;
                margin-bottom: 12px;
                gap: 10px;
            }

            .cm-message {
                min-height: 0;
            }
        }
    `);

    // ==========================================
    // 4. Select a local avatar image
    // ==========================================

    function selectAvatar() {
        const input = document.createElement('input');

        input.type = 'file';
        input.accept = 'image/png,image/jpeg,image/webp';
        input.style.display = 'none';

        document.body.appendChild(input);

        input.addEventListener('change', () => {
            const file = input.files[0];

            if (!file) {
                input.remove();
                return;
            }

            if (file.size > 2 * 1024 * 1024) {
                alert('Please select an image below 2 MB.');
                input.remove();
                return;
            }

            const reader = new FileReader();

            reader.onload = () => {
                avatar = reader.result;

                GM_setValue('avatar', avatar);

                refreshAvatars();

                alert('CyberMiyako avatar saved.');
                input.remove();
            };

            reader.onerror = () => {
                alert('Unable to read the selected image.');
                input.remove();
            };

            reader.readAsDataURL(file);
        });

        input.addEventListener('cancel', () => {
            input.remove();
        });

        input.click();
    }

    // ==========================================
    // 5. Render an avatar
    // ==========================================

    function addAvatar(message) {

        if (!avatar) return;

        if (message.querySelector(
            ':scope > .' + AVATAR_CLASS
        )) return;

        const wrapper = document.createElement('div');
        wrapper.className = AVATAR_CLASS;

        const image = document.createElement('img');
        image.src = avatar;
        image.alt = DISPLAY_NAME + ' avatar';

        const name = document.createElement('span');
        name.className = 'cm-avatar-name';
        name.textContent = DISPLAY_NAME;

        const disclosure = document.createElement('span');
        disclosure.className = 'cm-avatar-disclosure';
        disclosure.textContent = 'AI simulation';

        wrapper.append(image, name, disclosure);

        message.classList.add('cm-message');

        message.style.setProperty(
            '--cm-size',
            size + 'px'
        );

        // Keep all original message content intact.
        message.prepend(wrapper);
    }

    // ==========================================
    // 6. Remove custom avatars
    // ==========================================

    function removeAvatars() {
        document.querySelectorAll(
            '.' + AVATAR_CLASS
        ).forEach(el => el.remove());

        document.querySelectorAll(
            '.cm-message'
        ).forEach(el => {
            el.classList.remove('cm-message');
            el.style.removeProperty('--cm-size');
        });
    }

    // ==========================================
    // 7. Scan current conversation
    // ==========================================

    function scanMessages() {
        if (!enabled || !isTargetProject() || !avatar) {
            removeAvatars();
            return;
        }

        document.querySelectorAll(
            MESSAGE_SELECTOR
        ).forEach(addAvatar);
    }

    function refreshAvatars() {
        removeAvatars();
        scanMessages();
    }

    // ==========================================
    // 8. Observe webpage updates
    // ==========================================

    let scheduled = false;

    function scheduleScan() {
        if (scheduled) return;

        scheduled = true;

        requestAnimationFrame(() => {
            scheduled = false;
            scanMessages();
        });
    }

    const observer = new MutationObserver(scheduleScan);

    observer.observe(document.body, {
        childList: true,
        subtree: true
    });

    // Handle single-page application navigation.
    let previousURL = location.href;

    setInterval(() => {
        if (location.href !== previousURL) {
            previousURL = location.href;
            refreshAvatars();
        }
    }, 500);

    // ==========================================
    // 9. Tampermonkey menu commands
    // ==========================================

    GM_registerMenuCommand(
        'CyberMiyako: Select avatar',
        selectAvatar
    );

    GM_registerMenuCommand(
        'CyberMiyako: Toggle avatar',
        () => {
            enabled = !enabled;

            GM_setValue('enabled', enabled);

            refreshAvatars();

            alert(
                enabled
                    ? 'Avatar enabled.'
                    : 'Avatar disabled.'
            );
        }
    );

    GM_registerMenuCommand(
        'CyberMiyako: Change avatar size',
        () => {
            const value = prompt(
                'Avatar size in pixels (32–128):',
                size
            );

            if (value === null) return;

            const newSize = Number(value);

            if (
                !Number.isInteger(newSize) ||
                newSize < 32 ||
                newSize > 128
            ) {
                alert('Invalid avatar size.');
                return;
            }

            size = newSize;

            GM_setValue('avatarSize', size);

            refreshAvatars();
        }
    );

    GM_registerMenuCommand(
        'CyberMiyako: Reset avatar',
        () => {
            avatar = '';
            GM_setValue('avatar', '');
            removeAvatars();
        }
    );

    GM_registerMenuCommand(
        'CyberMiyako: Refresh avatars',
        refreshAvatars
    );

    // ==========================================
    // 10. Initialization
    // ==========================================

    scanMessages();

})();
