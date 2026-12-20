
import React, {
    useEffect,
    useRef,
    useState
} from 'react';

import { createRoot } from 'react-dom/client';

import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { remarkCjkAutolinks } from './chatLinks';
import { ACCEPT, combinedFiles, encodeFile, DraftAttachments, SavedAttachments } from './chatAttachments';
import type { Attachment } from './chatAttachments';

import SocialWatch from './social/SocialWatch';
import { useDesktopAlerts } from './social/desktopAlerts';

// @ts-ignore CSS is loaded by the frontend bundler.
import './style.css';


// ============================================================
// 1. Type definitions
// ============================================================

type ConversationMode = 'conversation' | 'assistant';
type MessageMode = ConversationMode | 'system';

type Session = {
    id: string;
    title: string;
    mode: ConversationMode;
    language?: ConversationLanguage | null;
};

type Message = {
    role: 'user' | 'assistant';
    content: string;
    id?: number;
    created_at?: string;
    mode?: MessageMode;
    attachments?: Attachment[];
};

type ParsedMessage = {
    bubbles: string[];
    note: string;
};

type Health = {
    mock: boolean;
    missing_files: string[];
    model: string;
};

type ActiveView = 'chat' | 'social';

type UnreadCountResponse = {
    count: number;
};


// ============================================================
// 2. API helper
// ============================================================

async function api<T>(
    path: string,
    init?: RequestInit
): Promise<T> {

    const response = await fetch(
        '/api' + path,
        init
    );

    if (!response.ok) {
        throw new Error(
            await response.text()
        );
    }

    if (response.status === 204) {
        return undefined as T;
    }

    return response.json();
}


// ============================================================
// 3. Message rendering protocol
// ============================================================

function parseMessage(
    content: string,
    streaming = false
): ParsedMessage {

    const lines = content
        .replace(/\r\n/g, '\n')
        .replace(/\r/g, '\n')
        .split('\n');

    const bubbles: string[] = [];
    const noteLines: string[] = [];

    let current: string[] = [];
    let inNote = false;

    let fenceChar = '';
    let fenceLength = 0;

    function flushBubble() {

        const text = current
            .join('\n')
            .trim();

        if (text) {
            bubbles.push(text);
        }

        current = [];
    }

    for (let i = 0; i < lines.length; i++) {

        const line = lines[i];
        const trimmed = line.trim();

        // Preserve fenced Markdown code blocks.

        const fence = line.match(
            /^ {0,3}(`{3,}|~{3,})(.*)$/
        );

        if (fence) {

            const marker = fence[1];

            if (!fenceChar) {

                fenceChar = marker[0];
                fenceLength = marker.length;

            } else if (
                marker[0] === fenceChar &&
                marker.length >= fenceLength &&
                !fence[2].trim()
            ) {

                fenceChar = '';
                fenceLength = 0;

            }

            if (inNote) {
                noteLines.push(line);
            } else {
                current.push(line);
            }

            continue;
        }

        // Only interpret protocol markers
        // outside fenced code blocks.

        if (!fenceChar) {

            const lastLine =
                i === lines.length - 1;

            // Hide partially received protocol markers
            // during streaming.

            if (
                streaming &&
                lastLine &&
                trimmed.startsWith('[') &&
                ['[[BUBBLE]]', '[[NOTE]]'].some(
                    marker =>
                        marker !== trimmed &&
                        marker.startsWith(trimmed)
                )
            ) {
                continue;
            }

            // Start a new dialogue bubble.

            if (
                !inNote &&
                trimmed === '[[BUBBLE]]'
            ) {

                flushBubble();
                continue;

            }

            // Everything after [[NOTE]]
            // belongs to the annotation.

            if (
                !inNote &&
                trimmed === '[[NOTE]]'
            ) {

                flushBubble();
                inNote = true;
                continue;

            }
        }

        if (inNote) {
            noteLines.push(line);
        } else {
            current.push(line);
        }
    }

    flushBubble();

    return {
        bubbles,
        note: noteLines.join('\n').trim()
    };
}


// ============================================================
// 4. Message timestamp formatting
// ============================================================

function formatMessageTime(
    value?: string
): string {

    if (!value) return '';

    const normalized =
        /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)
            ? value.replace(' ', 'T') + 'Z'
            : value;

    const date = new Date(normalized);

    if (Number.isNaN(date.getTime())) {
        return '';
    }

    return new Intl.DateTimeFormat(
        undefined,
        {
            hour: '2-digit',
            minute: '2-digit',
            hour12: false
        }
    ).format(date);
}


// ============================================================
// 5. Avatar component
// ============================================================

function Avatar() {

    const [failed, setFailed] =
        useState(false);

    return (

        <div className="avatar-frame">

            {failed ? (

                <span className="avatar-fallback">
                    M
                </span>

            ) : (

                <img
                    src="/api/assets/avatar"
                    className="avatar-image"
                    alt="Miyako avatar"
                    onError={() => setFailed(true)}
                />

            )}

        </div>
    );
}


// ============================================================
// 6. Markdown rendering component
// ============================================================

function MessageMarkdown({
    text
}: {
    text: string;
}) {

    return (

        <Markdown

            remarkPlugins={[remarkGfm, remarkCjkAutolinks]}

            components={{

                img: ({ alt }) => (

                    <span className="image-placeholder">
                        [Image: {alt || 'Not loaded'}]
                    </span>

                ),

                a: ({ href, children }) => (

                    <a
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer"
                    >
                        {children}
                    </a>

                )

            }}

        >

            {text}

        </Markdown>
    );
}


// ============================================================
// 7. Individual message rendering
// ============================================================

function MessageView({
    message,
    sid,
    streaming = false
}: {
    message: Message;
    sid: string;
    streaming?: boolean;
}) {

    const time = formatMessageTime(
        message.created_at
    );

    // User messages are rendered normally.
    // Do not interpret protocol markers in user input.

    if (message.role === 'user') {

        return (

            <div className="message user">

                <div
                    className="message-body user-message-body"
                    style={{
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'flex-end',
                        minWidth: 0,
                        maxWidth: '85%'
                    }}
                >

                    <SavedAttachments sid={sid} files={message.attachments} />
                    {message.content && <div className="bubble" style={{ maxWidth: '100%' }}>
                        <MessageMarkdown text={message.content} />
                    </div>}

                    {time && (

                        <div
                            className="message-time muted"
                            style={{ marginTop: 5 }}
                        >
                            {time}
                        </div>

                    )}

                </div>

            </div>
        );
    }

    // Historical messages keep their own mode, independent of the header.
    if (message.mode === 'system' || message.mode === 'assistant') {
        return (
            <div className="message assistant">
                <div className="message-body assistant-message-body" style={{ flex: 1, minWidth: 0 }}>
                    <div className="message-author" style={{ fontWeight: 600, marginBottom: 8 }}>
                        {message.mode === 'system' ? 'System' : 'Assistant'}
                        {time && <span className="message-time muted" style={{ marginLeft: 10, fontWeight: 400 }}>{time}</span>}
                    </div>
                    <div className="bubble">
                        <MessageMarkdown text={message.content || (streaming ? '…' : '(Empty message)')} />
                    </div>
                    {streaming && <div className="muted" role="status">Generating…</div>}
                </div>
            </div>
        );
    }

    // Assistant messages follow the rendering protocol.

    const parsed = parseMessage(
        message.content,
        streaming
    );

    const { bubbles, note } = parsed;

    return (

        <div className="message assistant">

            <Avatar />

            <div
                className="message-body assistant-message-body"
                style={{
                    flex: 1,
                    minWidth: 0,
                    maxWidth: '85%'
                }}
            >

                {/* Persona display name */}

                <div
                    className="message-author"
                    style={{
                        fontWeight: 600,
                        marginBottom: 8
                    }}
                >

                    <span>Miyako</span>

                    {time && (

                        <span
                            className="message-time muted"
                            style={{
                                marginLeft: 10,
                                fontWeight: 400
                            }}
                        >
                            {time}
                        </span>

                    )}

                </div>


                {/* Dialogue bubbles */}

                <div
                    className="message-bubbles"
                    style={{
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 8
                    }}
                >

                    {bubbles.map((bubble, index) => (

                        <div
                            key={index}
                            className="bubble"
                            style={{ maxWidth: '100%' }}
                        >

                            <MessageMarkdown
                                text={bubble}
                            />

                        </div>

                    ))}


                    {!bubbles.length && !note && (

                        <div
                            className={
                                'bubble' +
                                (streaming
                                    ? ' streaming-bubble'
                                    : '')
                            }
                            style={{ maxWidth: '100%' }}
                        >

                            {streaming
                                ? '…'
                                : message.content || '(Empty message)'}

                        </div>

                    )}

                </div>


                {/* Fixed message attribution */}

                <div
                    className="message-signature muted"
                    style={{ marginTop: 9 }}
                >

                    CyberMiyako · Simulated dialogue

                </div>


                {/* Optional contextual annotation */}

                {note && (

                    <div
                        className="message-note"
                        style={{
                            marginTop: 14,
                            paddingLeft: 12,
                            borderLeft: '2px solid var(--line)',
                            fontSize: 13,
                            lineHeight: 1.65,
                            color: 'var(--muted)',
                            fontStyle: 'italic',
                            overflowWrap: 'anywhere'
                        }}
                    >

                        <MessageMarkdown
                            text={note}
                        />

                    </div>

                )}


                {/* Streaming indicator */}

                {streaming && (

                    <div
                        className="streaming-indicator muted"
                        style={{ marginTop: 6 }}
                        role="status"
                    >

                        Generating…

                    </div>

                )}

            </div>

        </div>
    );
}


// ============================================================
// 8. Main application
// ============================================================

type ConversationLanguage = 'zh-CN' | 'ja-JP' | 'en-US';

const CONVERSATION_LANGUAGES: {
    code: ConversationLanguage;
    label: string;
}[] = [
    { code: 'zh-CN', label: '简体中文' },
    { code: 'ja-JP', label: '日本語' },
    { code: 'en-US', label: 'English' }
];

function conversationLanguageKey(id: string) {
    return `conversation-language:${id}`;
}

function getConversationLanguage(id: string) {
    const stored = localStorage.getItem(conversationLanguageKey(id));
    return CONVERSATION_LANGUAGES.find(language => language.code === stored)?.code;
}

function LanguageSelector({
    onSelect,
    onCancel,
    disabled
}: {
    onSelect: (language: ConversationLanguage) => void;
    onCancel: () => void;
    disabled: boolean;
}) {
    return (
        <div className="language-selector" role="group"
             aria-label="Select Conversation Language">
            <h3>Select Conversation Language</h3>
            <p className="muted">
                Choose your preferred language to start the conversation.
            </p>
            <div className="language-options">
                {CONVERSATION_LANGUAGES.map(language => (
                    <button
                        key={language.code}
                        type="button"
                        className="language-option"
                        lang={language.code}
                        disabled={disabled}
                        onClick={() => onSelect(language.code)}
                    >
                        {language.label}
                    </button>
                ))}
            </div>
            <button type="button" className="language-cancel"
                    disabled={disabled} onClick={onCancel}>
                Cancel
            </button>
        </div>
    );
}

function App() {
    useDesktopAlerts();

    // --------------------------------------------------------
    // 8.1 Chat states
    // --------------------------------------------------------

    const [sessions, setSessions] =
        useState<Session[]>([]);

    const [sid, setSid] =
        useState('');

    const [messages, setMessages] =
        useState<Message[]>([]);

    const [draft, setDraft] =
        useState('');
    const [files, setFiles] = useState<File[]>([]);
    const fileInput = useRef<HTMLInputElement>(null);
    function addFiles(incoming: File[]) {
        if (running.current || awaitingLanguage || !sid) return;
        try { setFiles(combinedFiles(files, incoming)); setError(''); }
        catch (e) { setError(String(e)); }
    }

    const [busy, setBusy] =
        useState(false);

    const [streaming, setStreaming] =
        useState(false);

    const [error, setError] =
        useState('');

    const [health, setHealth] =
        useState<Health>();

    const [openMenu, setOpenMenu] =
        useState<string | null>(null);


    // --------------------------------------------------------
    // 8.2 UI states
    // --------------------------------------------------------

    const [theme, setTheme] = useState(
        () => localStorage.getItem('theme') || 'light'
    );

    const [activeView, setActiveView] =
        useState<ActiveView>('chat');

    const [languagePendingSession, setLanguagePendingSession] =
        useState<string | null>(null);

    const awaitingLanguage =
        languagePendingSession === sid && Boolean(sid);


    // --------------------------------------------------------
    // 8.3 Social Watch states
    // --------------------------------------------------------

    const [
        socialUnreadCount,
        setSocialUnreadCount
    ] = useState(0);


    // --------------------------------------------------------
    // 8.4 References
    // --------------------------------------------------------

    const bottom =
        useRef<HTMLDivElement>(null);

    const running =
        useRef(false);

    const controller =
        useRef<AbortController | null>(null);


    // --------------------------------------------------------
    // 8.5 Derived states
    // --------------------------------------------------------

    const currentSession =
        sessions.find(session => session.id === sid);

    const currentMode = currentSession?.mode ?? 'assistant';

    const currentTitle =
        currentSession?.title || 'New Conversation';


    // ========================================================
    // 9. Session management
    // ========================================================

    async function refresh() {

        const rows =
            await api<Session[]>('/sessions');

        setSessions(rows);
    }


    // --------------------------------------------------------
    // 9.1 Select an existing session
    // --------------------------------------------------------

    async function select(id: string) {

        setOpenMenu(null);

        // Return from Social Watch without reloading
        // the currently active conversation.

        if (id === sid) {

            setActiveView('chat');
            return;

        }

        if (running.current) return;

        running.current = true;

        setBusy(true);
        setError('');

        try {

            const list = await api<Message[]>(
                '/sessions/' +
                encodeURIComponent(id) +
                '/messages'
            );

            setLanguagePendingSession(null);
            setSid(id);
            setMessages(list);
            setDraft('');
            setFiles([]);
            setActiveView('chat');

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);

        }
    }


    // --------------------------------------------------------
    // 9.2 Create a new session
    // --------------------------------------------------------

    async function newChat() {

        if (running.current) return;

        running.current = true;

        setBusy(true);
        setError('');
        setOpenMenu(null);

        try {

            const session = await api<Session>(
                '/sessions',
                {
                    method: 'POST'
                }
            );

            setSessions(previous => [
                session,
                ...previous.filter(
                    s => s.id !== session.id
                )
            ]);

            setLanguagePendingSession(null);
            setSid(session.id);
            setMessages([]);
            setDraft('');
            setFiles([]);
            setActiveView('chat');

            await refresh();

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);

        }
    }


    // --------------------------------------------------------
    // 9.3 Rename a session
    // --------------------------------------------------------

    async function renameChat(session: Session) {

        if (running.current) return;

        setOpenMenu(null);

        const input = window.prompt(
            'Please enter a new conversation name:',
            session.title
        );

        if (input === null) return;

        const title = input.trim();

        if (!title) {

            setError('The conversation name cannot be empty.');
            return;

        }

        if (title === session.title) return;

        if (title.length > 100) {

            setError(
                'The conversation name cannot exceed 100 characters.'
            );

            return;
        }

        running.current = true;

        setBusy(true);
        setError('');

        try {

            await api<Session>(
                '/sessions/' +
                encodeURIComponent(session.id),
                {
                    method: 'PATCH',

                    headers: {
                        'Content-Type': 'application/json'
                    },

                    body: JSON.stringify({
                        title
                    })
                }
            );

            setSessions(previous =>
                previous.map(s =>
                    s.id === session.id
                        ? { ...s, title }
                        : s
                )
            );

            await refresh();

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);

        }
    }


    // --------------------------------------------------------
    // 9.4 Delete a session
    // --------------------------------------------------------

    async function deleteChat(session: Session) {

        if (running.current) return;

        setOpenMenu(null);

        const confirmed = window.confirm(

            `Are you sure you want to delete the conversation 「${session.title}」?\n\n` +

            'All chat history in this conversation will be permanently deleted, ' +
            'This action cannot be undone.'

        );

        if (!confirmed) return;

        running.current = true;

        setBusy(true);
        setError('');

        try {

            await api<{
                success: boolean;
                id: string;
            }>(

                '/sessions/' +
                encodeURIComponent(session.id),

                {
                    method: 'DELETE'
                }
            );

            localStorage.removeItem(conversationLanguageKey(session.id));
            setLanguagePendingSession(previous => previous === session.id ? null : previous);

            const remaining = sessions.filter(
                s => s.id !== session.id
            );

            setSessions(remaining);

            // If the active session was deleted,
            // select another available session.

            if (sid === session.id) {

                setSid('');
                setMessages([]);
                setDraft('');
                setFiles([]);

                if (remaining.length > 0) {

                    const next = remaining[0];

                    const list = await api<Message[]>(

                        '/sessions/' +
                        encodeURIComponent(next.id) +
                        '/messages'

                    );

                    setSid(next.id);
                    setMessages(list);

                } else {

                    // Create an empty conversation when
                    // no previous sessions remain.

                    const created = await api<Session>(

                        '/sessions',

                        {
                            method: 'POST'
                        }

                    );

                    setSessions([created]);
                    setSid(created.id);
                    setMessages([]);

                }
            }

            await refresh();

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);

        }
    }


    // ========================================================
    // 10. Application initialization
    // ========================================================

    useEffect(() => {

        async function initialize() {

            running.current = true;

            setBusy(true);
            setError('');

            try {

                const healthResult =
                    await api<Health>('/health');

                setHealth(healthResult);

                let rows =
                    await api<Session[]>('/sessions');

                if (!rows.length) {

                    const created =
                        await api<Session>(
                            '/sessions',
                            {
                                method: 'POST'
                            }
                        );

                    rows = [created];

                }

                setSessions(rows);

                const selected = rows[0];

                const list = await api<Message[]>(

                    '/sessions/' +
                    encodeURIComponent(selected.id) +
                    '/messages'

                );

                setSid(selected.id);
                setMessages(list);

            } catch (e) {

                setError(String(e));

            } finally {

                running.current = false;
                setBusy(false);

            }
        }

        void initialize();

    }, []);


    // ========================================================
    // 11. UI effects
    // ========================================================

    // Scroll when messages change or the chat view is restored.

    useEffect(() => {

        if (activeView !== 'chat') return;

        bottom.current?.scrollIntoView({
            block: 'end'
        });

    }, [messages, activeView]);


    // Synchronize theme.

    useEffect(() => {

        document.documentElement.dataset.theme =
            theme;

        localStorage.setItem(
            'theme',
            theme
        );

    }, [theme]);


    // Close session menus when clicking outside them.

    useEffect(() => {

        if (!openMenu) return;

        function handleOutsideClick(
            event: MouseEvent
        ) {

            const target = event.target;

            if (
                target instanceof Element &&
                !target.closest('.session-item')
            ) {

                setOpenMenu(null);

            }
        }

        function handleEscape(
            event: KeyboardEvent
        ) {

            if (event.key === 'Escape') {

                setOpenMenu(null);

            }
        }

        document.addEventListener(
            'click',
            handleOutsideClick
        );

        document.addEventListener(
            'keydown',
            handleEscape
        );

        return () => {

            document.removeEventListener(
                'click',
                handleOutsideClick
            );

            document.removeEventListener(
                'keydown',
                handleEscape
            );

        };

    }, [openMenu]);


    // ========================================================
    // 12. Social Watch unread count
    // ========================================================

    useEffect(() => {

        // SocialWatch controls its own unread state
        // while the Social Watch page is open.

        if (activeView === 'social') return;

        let cancelled = false;

        async function refreshUnreadCount() {

            try {

                const result =
                    await api<UnreadCountResponse>(
                        '/social/unread-count'
                    );

                if (
                    !cancelled &&
                    typeof result.count === 'number'
                ) {

                    setSocialUnreadCount(
                        Math.max(0, result.count)
                    );

                }

            } catch {

                // A Social Watch error should not
                // interrupt the conversation UI.

            }
        }

        void refreshUnreadCount();

        const timer = window.setInterval(
            () => void refreshUnreadCount(),
            30000
        );

        return () => {

            cancelled = true;

            window.clearInterval(timer);

        };

    }, [activeView]);


    // ========================================================
    // 13. Send a message and process SSE
    // ========================================================

    async function send(
        overrideContent?: string,
        selectedLanguage?: ConversationLanguage
    ) {

        const content = (overrideContent ?? draft).trim();
        const selectedFiles = overrideContent === undefined ? files : [];

        if (
            (!content && !selectedFiles.length) ||
            !sid ||
            running.current ||
            activeView !== 'chat'
        ) {
            return;
        }

        if (files.length && ['CONVERSATION', 'EXIT'].includes(content.toUpperCase())) {
            setError('Remove attachments before sending a mode command.');
            return;
        }
        if (content.toUpperCase() === 'CONVERSATION' && !selectedLanguage) {
            setLanguagePendingSession(sid);
            setDraft('');
            setError('');
            return;
        }

        if (awaitingLanguage && !selectedLanguage) return;

        const isExit = content.toUpperCase() === 'EXIT';
        const isStart = content.toUpperCase() === 'CONVERSATION';
        const nextMode: ConversationMode = isExit ? 'assistant' : isStart ? 'conversation' : currentMode;
        const language = nextMode === 'conversation'
            ? selectedLanguage ?? currentSession?.language ?? getConversationLanguage(sid)
            : undefined;

        running.current = true;

        setBusy(true);
        setStreaming(true);
        setError('');
        setOpenMenu(null);
        setDraft('');
        setFiles([]);

        const id = sid;

        let accepted = false;
        let doneEvent = false;

        const now = new Date().toISOString();

        // Add temporary messages immediately.

        setMessages(previous => [

            ...previous,

            {
                role: 'user',
                content,
                created_at: now
            },

            {
                role: 'assistant',
                mode: isExit ? 'system' : nextMode,
                content: '',
                created_at: now
            }

        ]);

        const abortController =
            new AbortController();

        controller.current = abortController;

        let reader:
            ReadableStreamDefaultReader<Uint8Array>
            | undefined;

        try {

            const encoded = await Promise.all(selectedFiles.map(encodeFile));
            if (abortController.signal.aborted) throw new Error('Send cancelled.');
            const response = await fetch(

                '/api/sessions/' +
                encodeURIComponent(id) +
                '/chat',

                {
                    method: 'POST',

                    headers: {
                        'Content-Type': 'application/json'
                    },

                    body: JSON.stringify({
                        content,
                        language,
                        attachments: encoded
                    }),

                    signal: abortController.signal
                }

            );

            if (!response.ok) {

                throw new Error(
                    await response.text()
                );

            }

            if (!response.body) {

                throw new Error(
                    'Response stream is unavailable.'
                );

            }

            reader = response.body.getReader();

            const decoder = new TextDecoder();

            let buffer = '';


            function processFrame(frame: string) {

                const data = frame
                    .split(/\r?\n/)
                    .filter(line =>
                        line.startsWith('data:')
                    )
                    .map(line =>
                        line.slice(5).replace(/^ /, '')
                    )
                    .join('\n');

                if (!data) return;

                const event = JSON.parse(data);

                switch (event.type) {

                    case 'accepted':

                        accepted = true;
                        if (Array.isArray(event.attachments)) {
                            setMessages(previous => previous.map((message, index) =>
                                index === previous.length - 2 ? {...message, attachments: event.attachments} : message));
                        }
                        setSessions(previous => previous.map(session =>
                            session.id === id
                                ? { ...session, mode: event.mode, language: event.language }
                                : session
                        ));
                        if (isExit) localStorage.removeItem(conversationLanguageKey(id));
                        break;


                    case 'delta':

                        if (
                            typeof event.text === 'string'
                        ) {

                            const delta = event.text;

                            setMessages(previous =>

                                previous.map(
                                    (message, index) =>

                                        index === previous.length - 1

                                            ? {
                                                ...message,
                                                content:
                                                    message.content +
                                                    delta
                                            }

                                            : message
                                )
                            );
                        }

                        break;


                    case 'error':

                        throw new Error(
                            event.message ||
                            'Response failed.'
                        );


                    case 'done':

                        doneEvent = true;
                        break;

                }
            }


            // Read streaming events.

            while (true) {

                const {
                    value,
                    done
                } = await reader.read();

                buffer += decoder.decode(
                    value,
                    {
                        stream: !done
                    }
                );

                // Support both LF and CRLF SSE separators.

                let separator =
                    buffer.match(/\r?\n\r?\n/);

                while (
                    separator &&
                    separator.index !== undefined
                ) {

                    const split = separator.index;

                    const frame =
                        buffer.slice(0, split);

                    buffer = buffer.slice(
                        split + separator[0].length
                    );

                    processFrame(frame);

                    separator =
                        buffer.match(/\r?\n\r?\n/);

                }

                if (done) {

                    if (buffer.trim()) {
                        processFrame(buffer);
                    }

                    break;
                }
            }

            if (!doneEvent) {

                throw new Error(
                    'Stream interrupted.'
                );

            }

        } catch (e) {

            const aborted =
                abortController.signal.aborted;

            if (!aborted) {

                setError(String(e));

            }

            // Recover unsent input when the backend
            // did not acknowledge the request.

            if (!accepted) {
                setFiles(selectedFiles);
                setDraft(previous =>
                    previous || content
                );

            }

        } finally {

            if (reader) {

                try {
                    await reader.cancel();
                } catch {
                    // The stream may already be closed.
                }

                reader.releaseLock();

            }

            setStreaming(false);
            controller.current = null;

            // Reload the authoritative conversation
            // from the backend database.

            try {

                const savedMessages =
                    await api<Message[]>(

                        '/sessions/' +
                        encodeURIComponent(id) +
                        '/messages'

                    );

                setMessages(savedMessages);

                await refresh();

            } catch (e) {

                setError(previous =>
                    previous || String(e)
                );

            }

            running.current = false;
            setBusy(false);

        }
    }


    // --------------------------------------------------------
    // 13.1 Stop generation
    // --------------------------------------------------------

    function selectConversationLanguage(language: ConversationLanguage) {
        if (!sid || !awaitingLanguage || running.current || activeView !== 'chat') {
            return;
        }

        setLanguagePendingSession(null);
        void send('CONVERSATION', language);
    }

    function stopGeneration() {

        controller.current?.abort();

    }


    // ========================================================
    // 14. Application rendering
    // ========================================================

    return (

        <div className="layout">

            {/* ============================================ */}
            {/* 14.1 Sidebar                                 */}
            {/* ============================================ */}

            <aside>

                <h2>CyberMiyako</h2>


                {/* New conversation */}

                <button

                    type="button"

                    disabled={busy}

                    onClick={() => void newChat()}

                >

                    ＋ New Conversation

                </button>


                {/* Conversation view */}

                <button

                    type="button"

                    className={
                        activeView === 'chat'
                            ? 'nav-button selected'
                            : 'nav-button'
                    }

                    onClick={() => {

                        setOpenMenu(null);
                        setActiveView('chat');

                    }}

                >

                    Chat

                </button>


                {/* Social Watch view */}

                <button

                    type="button"

                    className={
                        activeView === 'social'
                            ? 'nav-button selected'
                            : 'nav-button'
                    }

                    onClick={() => {

                        setOpenMenu(null);
                        setActiveView('social');

                    }}

                    style={{
                        display: 'flex',
                        alignItems: 'center',
                        textAlign: 'center',
                        justifyContent: 'center',
                        gap: 6
                    }}

                >

                    <span>Social Watch</span>

                    {socialUnreadCount > 0 && (

                        <span
                            className="unread-badge"
                            style={{
                                background: 'var(--accent)',
                                color: '#fff',
                                borderRadius: 999,
                                padding: '2px 7px',
                                fontSize: 12,
                                flexShrink: 0
                            }}
                        >

                            {socialUnreadCount > 99
                                ? '99+'
                                : socialUnreadCount}

                        </span>

                    )}

                </button>


                <div className="sidebar-section-label muted">

                    Chat History

                </div>


                {/* Session list */}

                <div className="sessions">

                    {sessions.map(session => (

                        <div

                            key={session.id}

                            className={
                                'session-item' +

                                (
                                    session.id === sid &&
                                    activeView === 'chat'

                                        ? ' selected'

                                        : ''
                                )
                            }

                            style={{
                                borderRadius: 12,
                                minWidth: 0
                            }}

                        >

                            <div

                                className="session-row"

                                style={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    gap: 2,
                                    minWidth: 0
                                }}

                            >

                                {/* Session title */}

                                <button

                                    type="button"

                                    className="session-title"

                                    disabled={
                                        busy &&
                                        session.id !== sid
                                    }

                                    title={session.title}

                                    onClick={() =>
                                        void select(session.id)
                                    }

                                    style={{
                                        flex: 1,
                                        minWidth: 0,
                                        overflow: 'hidden',
                                        textOverflow: 'ellipsis',
                                        whiteSpace: 'nowrap',
                                        border: 0,
                                        background: 'transparent'
                                    }}

                                >

                                    {session.title}

                                </button>


                                {/* Session options */}

                                <button

                                    type="button"

                                    className="session-menu-button"

                                    disabled={busy}

                                    aria-label={
                                        `${session.title}: Conversation Options`
                                    }

                                    aria-expanded={
                                        openMenu === session.id
                                    }

                                    onClick={() =>

                                        setOpenMenu(previous =>

                                            previous === session.id

                                                ? null

                                                : session.id
                                        )

                                    }

                                    style={{
                                        flexShrink: 0,
                                        padding: '5px 8px',
                                        border: 0,
                                        background: 'transparent'
                                    }}

                                >

                                    ⋯

                                </button>

                            </div>


                            {/* Rename / delete menu */}

                            {openMenu === session.id && (

                                <div

                                    className="session-menu"

                                    style={{
                                        display: 'flex',
                                        flexDirection: 'column',
                                        gap: 4,
                                        padding: 6,
                                        background: 'var(--panel)',
                                        border: '1px solid var(--line)',
                                        borderRadius: 10
                                    }}

                                >

                                    <button

                                        type="button"

                                        disabled={busy}

                                        onClick={() =>
                                            void renameChat(session)
                                        }

                                    >

                                        Rename Conversation

                                    </button>


                                    <button

                                        type="button"

                                        className="delete-action"

                                        disabled={busy}

                                        onClick={() =>
                                            void deleteChat(session)
                                        }

                                        style={{
                                            color: '#d85b68'
                                        }}

                                    >

                                        Delete Conversation

                                    </button>

                                </div>

                            )}

                        </div>

                    ))}

                </div>


                {/* Theme switch */}

                <button

                    type="button"

                    onClick={() =>

                        setTheme(
                            theme === 'light'
                                ? 'dark'
                                : 'light'
                        )

                    }

                >

                    {theme === 'light'
                        ? 'Switch to Dark Theme'
                        : 'Switch to Light Theme'}

                </button>


                <p className="muted">

                    CyberMiyako · Phase 2

                </p>

            </aside>


            {/* ============================================ */}
            {/* 14.2 Main content                            */}
            {/* ============================================ */}

            <main>

                {/* ======================================== */}
                {/* Social Watch view                        */}
                {/* ======================================== */}

                {activeView === 'social' ? (

                    <>

                        {error && (

                            <div
                                role="alert"
                                className="notice"
                            >
                                {error}
                            </div>

                        )}

                        <SocialWatch

                            onUnreadChange={
                                setSocialUnreadCount
                            }

                        />

                    </>

                ) : (

                    <>

                        {/* ================================ */}
                        {/* 14.3 Conversation header         */}
                        {/* ================================ */}

                        <header className="chat-header">

                            {currentMode === 'conversation' && <Avatar />}

                            <div

                                className="chat-header-persona"

                                style={{
                                    minWidth: 0
                                }}

                            >

                                <strong>{currentMode === 'conversation' ? 'Miyako' : 'Assistant'}</strong>

                                <small>

                                    {currentMode === 'conversation' ? 'Fictional persona simulation' : 'Assistant Mode'}

                                    {' · '}

                                    {
                                        health?.mock

                                            ? 'Mock'

                                            : health?.model || 'Offline'
                                    }

                                </small>

                            </div>


                            {/* Current conversation title */}

                            <div

                                className="chat-header-title"

                                style={{
                                    marginLeft: 'auto',
                                    textAlign: 'right',
                                    minWidth: 0,
                                    maxWidth: '48%'
                                }}

                            >

                                <small>

                                    Current Conversation

                                </small>

                                <strong

                                    title={currentTitle}

                                    style={{
                                        display: 'block',
                                        overflow: 'hidden',
                                        textOverflow: 'ellipsis',
                                        whiteSpace: 'nowrap',
                                        marginTop: 4
                                    }}

                                >

                                    {currentTitle}

                                </strong>

                            </div>

                        </header>


                        {/* ================================= */}
                        {/* 14.4 Persona health information   */}
                        {/* ================================= */}

                        {health?.missing_files.length ? (

                            <details className="notice">

                                <summary>

                                    Missing

                                    {' '}

                                    {health.missing_files.length}

                                    {' '}

                                    persona files

                                    {' '}

                                    {
                                        health.mock

                                            ? '(Mock mode can continue)'
                                            : '(Unavailable in real mode)'
                                    }

                                </summary>

                                {health.missing_files.map(file => (

                                    <div key={file}>

                                        {file}

                                    </div>

                                ))}

                            </details>

                        ) : null}


                        {/* ================================= */}
                        {/* 14.5 Conversation messages        */}
                        {/* ================================= */}

                        <section

                            className="conversation"

                            aria-label="Conversation History"

                        >

                            {!messages.length && !awaitingLanguage && (

                                <p className="muted">

                                    {busy
                                        ? 'Loading conversation…'
                                        : 'Start a new conversation'}

                                </p>

                            )}


                            {messages.map((message, index) => (

                                <MessageView

                                    key={
                                        message.id !== undefined

                                            ? `${sid}-${message.id}`

                                            : `${sid}-pending-${index}`
                                    }

                                    message={message}
                                    sid={sid}

                                    streaming={

                                        streaming &&

                                        message.id === undefined &&

                                        message.role === 'assistant' &&

                                        index === messages.length - 1

                                    }

                                />

                            ))}


                            {awaitingLanguage && (
                                <LanguageSelector
                                    disabled={busy}
                                    onSelect={selectConversationLanguage}
                                    onCancel={() => setLanguagePendingSession(null)}
                                />
                            )}

                            <div ref={bottom} />

                        </section>


                        {/* ================================= */}
                        {/* 14.6 Error display                 */}
                        {/* ================================= */}

                        {error && (

                            <div

                                role="alert"

                                className="notice"

                            >

                                {error}

                            </div>

                        )}


                        {/* ================================= */}
                        {/* 14.7 Message composer              */}
                        {/* ================================= */}

                        <form

                            className="chat-composer"
                            onDragOver={event => {
                                if (event.dataTransfer.types.includes('Files')) event.preventDefault();
                            }}
                            onDrop={event => {
                                if (event.dataTransfer.files.length) {
                                    event.preventDefault();
                                    addFiles(Array.from(event.dataTransfer.files));
                                }
                            }}

                            onSubmit={event => {

                                event.preventDefault();

                                void send();

                            }}

                        >

                            <DraftAttachments files={files} disabled={busy}
                                remove={i => setFiles(previous => previous.filter((_, index) => index !== i))} />
                            <input type="file" ref={fileInput} accept={ACCEPT} multiple hidden
                                onChange={event => {
                                    addFiles(Array.from(event.target.files ?? []));
                                    event.target.value = '';
                                }} />
                            <button type="button" className="attach-button" aria-label="Attach files"
                                title="Attach images or documents" disabled={busy || awaitingLanguage || !sid}
                                onClick={() => fileInput.current?.click()}>+</button>
                            <textarea

                                aria-label="Message"
                                onPaste={event => {
                                    const incoming = Array.from(event.clipboardData.files);
                                    if (incoming.length) {
                                        event.preventDefault();
                                        addFiles(incoming);
                                    }
                                }}

                                value={draft}

                                onChange={event =>

                                    setDraft(
                                        event.target.value
                                    )

                                }

                                disabled={awaitingLanguage}

                                placeholder={
                                    awaitingLanguage
                                        ? 'Select a conversation language first...'
                                        : 'Type a message...'
                                }

                                maxLength={12000}

                                onKeyDown={event => {

                                    if (

                                        event.key === 'Enter' &&

                                        !event.shiftKey &&

                                        !event.nativeEvent.isComposing

                                    ) {

                                        event.preventDefault();

                                        void send();

                                    }

                                }}

                            />


                            {streaming ? (

                                <button

                                    type="button"

                                    className="stop-button"

                                    onClick={stopGeneration}

                                >

                                    Stop

                                </button>

                            ) : (

                                <button

                                    type="submit"

                                    className="send-button"

                                    disabled={

                                        busy ||

                                        !sid ||

                                        awaitingLanguage ||

                                        (!draft.trim() && !files.length)

                                    }

                                >

                                    Send

                                </button>

                            )}

                        </form>

                    </>

                )}

            </main>

        </div>

    );
}


// ============================================================
// 15. Application entry point
// ============================================================

createRoot(
    document.getElementById('root')!
).render(
    <App />
);
