
import React, {
    useEffect,
    useLayoutEffect,
    useRef,
    useState
} from 'react';

import {createRoot} from 'react-dom/client';

import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

// @ts-ignore CSS is loaded by the frontend bundler.
import './style.css';


// =========================================
// 1. Type Definitions
// =========================================

type Session = {
    id: string;
    title: string;
};

type Message = {
    role: 'user' | 'assistant';
    content: string;
    id?: number;
    created_at?: string;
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

type StreamEvent =
    | {type: 'accepted'}
    | {type: 'delta'; text: string}
    | {type: 'error'; message: string}
    | {type: 'done'};


// =========================================
// 2. API Helper
// =========================================

async function api<T>(
    path: string,
    init?: RequestInit
): Promise<T> {

    const response = await fetch(
        '/api' + path,
        init
    );

    if (!response.ok) {
        throw new Error(await response.text());
    }

    return response.json();
}


// =========================================
// 3. Message Rendering Parser
// =========================================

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

        // Protocol markers are recognized only
        // outside fenced code blocks.

        if (!fenceChar && !inNote) {

            const lastLine =
                i === lines.length - 1;

            // Hide incomplete protocol markers
            // during SSE streaming.

            if (
                streaming &&
                lastLine &&
                !/^[ \t]/.test(line) &&
                trimmed.startsWith('[') &&
                ['[[BUBBLE]]', '[[NOTE]]'].some(
                    marker =>
                        marker !== trimmed &&
                        marker.startsWith(trimmed)
                )
            ) {
                continue;
            }

            // Ignore indented markers so that
            // indented Markdown code is preserved.

            if (
                line.trimEnd() === '[[BUBBLE]]'
            ) {

                flushBubble();
                continue;
            }

            if (
                line.trimEnd() === '[[NOTE]]'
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


// =========================================
// 4. Timestamp Utilities
// =========================================

function parseMessageDate(
    value?: string
): Date | null {

    if (!value) return null;

    // SQLite CURRENT_TIMESTAMP uses UTC.

    const normalized =
        /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)
            ? value.replace(' ', 'T') + 'Z'
            : value;

    const date = new Date(normalized);

    if (Number.isNaN(date.getTime())) {
        return null;
    }

    return date;
}


function formatMessageTime(
    value?: string
): string {

    const date = parseMessageDate(value);

    if (!date) return '';

    return new Intl.DateTimeFormat(
        undefined,
        {
            hour: '2-digit',
            minute: '2-digit',
            hour12: false
        }
    ).format(date);
}


// =========================================
// 5. Avatar Component
// =========================================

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


// =========================================
// 6. Markdown Rendering Component
// =========================================

function MessageMarkdown({
    text
}: {
    text: string;
}) {

    return (

        <Markdown
            remarkPlugins={[remarkGfm]}

            components={{

                img: ({alt}) => (

                    <span className="image-placeholder">
                        [图片：{alt || '未加载'}]
                    </span>

                ),

                a: ({href, children}) => (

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


// =========================================
// 7. Message Rendering Component
// =========================================

function MessageView({
    message,
    streaming = false
}: {
    message: Message;
    streaming?: boolean;
}) {

    const assistant =
        message.role === 'assistant';

    const [copyStatus, setCopyStatus] =
        useState('');

    const parsed: ParsedMessage = assistant

        ? parseMessage(
            message.content,
            streaming
        )

        : {
            bubbles: [message.content],
            note: ''
        };

    const formattedTime =
        formatMessageTime(message.created_at);

    const messageDate =
        parseMessageDate(message.created_at);


    // Copy the complete visible message,
    // excluding internal rendering markers.

    async function copyMessage() {

        const text = [

            ...parsed.bubbles,

            ...(parsed.note
                ? ['Context note:\n' + parsed.note]
                : [])

        ].join('\n\n');

        try {

            await navigator.clipboard.writeText(
                text
            );

            setCopyStatus('已复制');

        } catch {

            setCopyStatus(
                '复制失败，请手动选择文字'
            );
        }
    }


    // Clear copy status automatically.

    useEffect(() => {

        if (!copyStatus) return;

        const timer = window.setTimeout(
            () => setCopyStatus(''),
            2000
        );

        return () => window.clearTimeout(timer);

    }, [copyStatus]);


    return (

        <div className={'message ' + message.role}>

            {assistant && <Avatar/>}

            <div className="message-body">


                {/* Speaker name and timestamp */}

                <div className="message-heading">

                    <span className="speaker-name">

                        {assistant
                            ? 'Miyako'
                            : 'You'}

                    </span>

                    {formattedTime && messageDate && (

                        <time
                            className="message-time"
                            dateTime={
                                messageDate.toISOString()
                            }
                            title={
                                messageDate.toLocaleString()
                            }
                        >
                            {formattedTime}
                        </time>

                    )}

                </div>


                {/* Dialogue bubbles */}

                <div className="message-bubbles">

                    {parsed.bubbles.map(
                        (text, index) => (

                            <div
                                key={index}
                                className="bubble"
                            >

                                <MessageMarkdown
                                    text={text}
                                />

                            </div>

                        )
                    )}


                    {/* Waiting for the first token */}

                    {streaming &&
                        parsed.bubbles.length === 0 &&
                        !parsed.note && (

                            <div
                                className="bubble typing-indicator"
                                role="status"
                                aria-label="正在生成回复"
                            >

                                <span/>
                                <span/>
                                <span/>

                            </div>

                        )}

                </div>


                {/* Fixed persona disclosure */}

                {assistant &&
                    !streaming &&
                    (
                        parsed.bubbles.length > 0 ||
                        parsed.note
                    ) && (

                        <div className="message-signature">

                            CyberMiyako · Simulated dialogue

                        </div>

                    )}


                {/* Optional contextual note */}

                {assistant && parsed.note && (

                    <div className="message-note">

                        <div className="note-label">

                            Context note

                        </div>

                        <MessageMarkdown
                            text={parsed.note}
                        />

                    </div>

                )}


                {/* Message actions */}

                {!streaming &&
                    message.content.trim() && (

                        <div className="message-actions">

                            <button
                                type="button"
                                className="message-action"
                                title="复制消息"
                                aria-label="复制消息"
                                onClick={() =>
                                    void copyMessage()
                                }
                            >

                                <svg
                                    width="16"
                                    height="16"
                                    viewBox="0 0 24 24"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="1.8"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                    aria-hidden="true"
                                >

                                    <rect
                                        x="8"
                                        y="8"
                                        width="12"
                                        height="12"
                                        rx="2"
                                    />

                                    <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>

                                </svg>

                                <span>复制</span>

                            </button>

                            {copyStatus && (

                                <span
                                    className="copy-status"
                                    role="status"
                                >
                                    {copyStatus}
                                </span>

                            )}

                        </div>

                    )}

            </div>

        </div>
    );
}


// =========================================
// 8. Main Application
// =========================================

function App() {


    // =====================================
    // 8.1 Application State
    // =====================================

    const [sessions, setSessions] =
        useState<Session[]>([]);

    const [openMenu, setOpenMenu] =
        useState<string | null>(null);

    const [sid, setSid] =
        useState('');

    const [messages, setMessages] =
        useState<Message[]>([]);

    const [draft, setDraft] =
        useState('');

    const [busy, setBusy] =
        useState(false);

    const [streaming, setStreaming] =
        useState(false);

    const [error, setError] =
        useState('');

    const [health, setHealth] =
        useState<Health>();

    const [theme, setTheme] = useState(() => {

        const saved =
            localStorage.getItem('theme');

        return saved === 'dark'
            ? 'dark'
            : 'light';
    });

    const [
        showScrollButton,
        setShowScrollButton
    ] = useState(false);


    // =====================================
    // 8.2 References
    // =====================================

    const conversationRef =
        useRef<HTMLElement>(null);

    const autoScroll =
        useRef(true);

    const running =
        useRef(false);

    const controller =
        useRef<AbortController | null>(null);


    // =====================================
    // 8.3 Session Utilities
    // =====================================

    async function refresh() {

        const rows =
            await api<Session[]>('/sessions');

        setSessions(rows);

        return rows;
    }


    const activeSession = sessions.find(
        session => session.id === sid
    );


    // =====================================
    // 8.4 Scroll Management
    // =====================================

    function handleConversationScroll() {

        const el = conversationRef.current;

        if (!el) return;

        const distance =
            el.scrollHeight -
            el.scrollTop -
            el.clientHeight;

        const nearBottom =
            distance < 100;

        autoScroll.current =
            nearBottom;

        setShowScrollButton(
            !nearBottom
        );
    }


    function scrollToBottom(
        behavior: ScrollBehavior = 'auto'
    ) {

        autoScroll.current = true;

        const el =
            conversationRef.current;

        if (el) {

            el.scrollTo({
                top: el.scrollHeight,
                behavior
            });
        }

        setShowScrollButton(false);
    }


    // Scroll when a different session
    // becomes active.

    useLayoutEffect(() => {

        scrollToBottom();

    }, [sid]);


    // Follow streamed messages only when
    // the user is already near the bottom.

    useLayoutEffect(() => {

        if (autoScroll.current) {
            scrollToBottom();
        }

    }, [messages, streaming]);


    // =====================================
    // 8.5 Select Session
    // =====================================

    async function select(id: string) {

        if (running.current) return;

        if (id === sid) return;

        running.current = true;

        setBusy(true);
        setError('');
        setOpenMenu(null);

        try {

            const list =
                await api<Message[]>(
                    '/sessions/' +
                    id +
                    '/messages'
                );

            autoScroll.current = true;

            setSid(id);
            setMessages(list);
            setDraft('');

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);
        }
    }


    // =====================================
    // 8.6 Create Session
    // =====================================

    async function newChat() {

        if (running.current) return;

        running.current = true;

        setBusy(true);
        setError('');
        setOpenMenu(null);

        try {

            const session =
                await api<Session>(
                    '/sessions',
                    {
                        method: 'POST'
                    }
                );

            autoScroll.current = true;

            setSessions(previous => [
                session,

                ...previous.filter(
                    s => s.id !== session.id
                )
            ]);

            setSid(session.id);
            setMessages([]);
            setDraft('');

            await refresh();

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);
        }
    }


    // =====================================
    // 8.7 Rename Session
    // =====================================

    async function renameChat(
        session: Session
    ) {

        if (running.current) return;

        setOpenMenu(null);

        const input = window.prompt(
            '请输入新的会话名称：',
            session.title
        );

        if (input === null) return;

        const title = input.trim();

        if (!title || title === session.title) {
            return;
        }

        if (title.length > 100) {

            setError(
                '会话名称不能超过100个字符。'
            );

            return;
        }

        running.current = true;

        setBusy(true);
        setError('');

        try {

            const updated =
                await api<Session>(
                    '/sessions/' + session.id,
                    {
                        method: 'PATCH',

                        headers: {
                            'Content-Type':
                                'application/json'
                        },

                        body: JSON.stringify({
                            title
                        })
                    }
                );

            setSessions(previous =>

                previous.map(s =>
                    s.id === session.id
                        ? {
                            ...s,
                            title: updated.title
                        }
                        : s
                )

            );

        } catch (e) {

            setError(String(e));

        } finally {

            running.current = false;
            setBusy(false);
        }
    }


    // =====================================
    // 8.8 Delete Session
    // =====================================

    async function deleteChat(
        session: Session
    ) {

        if (running.current) return;

        setOpenMenu(null);

        const confirmed = window.confirm(

            '确定删除「' +
            session.title +
            '」吗？\n\n' +

            '该会话中的全部聊天记录将被永久删除，' +

            '此操作无法撤销。'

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

                '/sessions/' + session.id,

                {
                    method: 'DELETE'
                }
            );

            const remaining =
                sessions.filter(
                    s => s.id !== session.id
                );

            setSessions(remaining);


            // When deleting the active session:

            if (sid === session.id) {

                setSid('');
                setMessages([]);
                setDraft('');

                autoScroll.current = true;

                if (remaining.length > 0) {

                    const next =
                        remaining[0];

                    const list =
                        await api<Message[]>(

                            '/sessions/' +
                            next.id +
                            '/messages'

                        );

                    setSid(next.id);
                    setMessages(list);

                } else {

                    // Create an empty session
                    // if all sessions are deleted.

                    const created =
                        await api<Session>(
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


    // =====================================
    // 8.9 Initialization
    // =====================================

    useEffect(() => {

        async function initialize() {

            running.current = true;

            setBusy(true);
            setError('');

            try {

                const status =
                    await api<Health>('/health');

                setHealth(status);

                let rows =
                    await api<Session[]>('/sessions');

                if (!rows.length) {

                    rows = [

                        await api<Session>(
                            '/sessions',
                            {
                                method: 'POST'
                            }
                        )

                    ];
                }

                setSessions(rows);

                const first = rows[0];

                const history =
                    await api<Message[]>(

                        '/sessions/' +
                        first.id +
                        '/messages'

                    );

                autoScroll.current = true;

                setSid(first.id);
                setMessages(history);

            } catch (e) {

                setError(String(e));

            } finally {

                running.current = false;
                setBusy(false);
            }
        }

        void initialize();

        return () => {
            controller.current?.abort();
        };

    }, []);


    // =====================================
    // 8.10 Theme Management
    // =====================================

    useEffect(() => {

        document.documentElement.dataset.theme =
            theme;

        localStorage.setItem(
            'theme',
            theme
        );

    }, [theme]);


    // =====================================
    // 8.11 Browser Page Title
    // =====================================

    useEffect(() => {

        document.title = activeSession

            ? activeSession.title + ' · CyberMiyako'

            : 'CyberMiyako';

    }, [activeSession?.title]);


    // =====================================
    // 8.12 Send Message and SSE Streaming
    // =====================================

    async function send() {

        const content =
            draft.trim();

        if (
            !content ||
            !sid ||
            running.current
        ) {
            return;
        }

        running.current = true;

        setBusy(true);
        setStreaming(true);

        setError('');
        setDraft('');
        setOpenMenu(null);

        autoScroll.current = true;
        setShowScrollButton(false);

        const id = sid;

        let accepted = false;
        let streamError = '';

        const now =
            new Date().toISOString();

        const requestController =
            new AbortController();

        controller.current =
            requestController;


        // Add optimistic user message
        // and assistant placeholder.

        setMessages(previous => [

            ...previous,

            {
                role: 'user',
                content,
                created_at: now
            },

            {
                role: 'assistant',
                content: '',
                created_at: now
            }

        ]);


        let reader:
            ReadableStreamDefaultReader<Uint8Array>
            | undefined;


        try {

            const response = await fetch(

                '/api/sessions/' +
                id +
                '/chat',

                {

                    method: 'POST',

                    headers: {
                        'Content-Type':
                            'application/json'
                    },

                    body: JSON.stringify({
                        content
                    }),

                    signal:
                        requestController.signal
                }

            );

            if (!response.ok) {

                throw new Error(
                    await response.text()
                );
            }

            if (!response.body) {

                throw new Error(
                    'Response stream unavailable'
                );
            }

            reader =
                response.body.getReader();

            const decoder =
                new TextDecoder();

            let buffer = '';

            let doneEvent = false;


            // Process complete SSE frames.

            while (true) {

                const {value, done} =
                    await reader.read();

                buffer += decoder.decode(
                    value,
                    {
                        stream: !done
                    }
                );


                // Support both LF and CRLF
                // SSE frame separators.

                while (true) {

                    const separator =
                        /\r?\n\r?\n/.exec(buffer);

                    if (!separator) break;

                    const frame = buffer.slice(
                        0,
                        separator.index
                    );

                    buffer = buffer.slice(

                        separator.index +
                        separator[0].length

                    );


                    // Collect SSE data fields.

                    const data = frame
                        .split(/\r?\n/)
                        .filter(
                            line =>
                                line.startsWith('data:')
                        )
                        .map(
                            line =>
                                line.slice(5)
                                    .replace(/^ /, '')
                        )
                        .join('\n');

                    if (!data) continue;


                    const event =
                        JSON.parse(data) as StreamEvent;


                    // User message accepted.

                    if (event.type === 'accepted') {
                        accepted = true;
                    }


                    // Append streamed text.

                    if (event.type === 'delta') {

                        accepted = true;

                        setMessages(previous =>

                            previous.map(
                                (message, index) =>

                                    index === previous.length - 1 &&
                                    message.role === 'assistant'

                                        ? {

                                            ...message,

                                            content:
                                                message.content +
                                                event.text

                                        }

                                        : message
                            )

                        );
                    }


                    // Backend error.

                    if (event.type === 'error') {

                        throw new Error(
                            event.message
                        );
                    }


                    // Generation completed.

                    if (event.type === 'done') {

                        doneEvent = true;
                        accepted = true;
                    }
                }

                if (done) break;
            }


            if (!doneEvent) {

                throw new Error(
                    'Stream interrupted'
                );
            }


        } catch (e) {

            if (requestController.signal.aborted) {

                streamError =
                    '已停止生成。';

            } else {

                streamError =
                    String(e);
            }


            // Restore the input if the backend
            // has not accepted the message.

            if (!accepted) {

                setDraft(previous =>
                    previous || content
                );
            }


        } finally {


            // Release the stream reader,
            // including after an error.

            if (reader) {

                try {

                    await reader.cancel();

                } catch {

                    // The stream may already be closed.

                } finally {

                    reader.releaseLock();
                }
            }

            setStreaming(false);


            // Reload authoritative history
            // from the SQLite database.

            try {

                const saved =
                    await api<Message[]>(

                        '/sessions/' +
                        id +
                        '/messages'

                    );

                setMessages(saved);

            } catch (e) {

                // Preserve non-empty messages if
                // reloading the database fails.

                setMessages(previous =>
                    previous.filter(
                        message =>
                            message.content.trim() !== ''
                    )
                );

                streamError = [

                    streamError,

                    '历史记录同步失败：' +
                    String(e)

                ].filter(Boolean).join('\n');
            }


            // Refresh automatic session titles.

            try {

                await refresh();

            } catch (e) {

                streamError = [

                    streamError,

                    '会话列表同步失败：' +
                    String(e)

                ].filter(Boolean).join('\n');
            }


            if (streamError) {

                setError(streamError);
            }

            controller.current = null;

            running.current = false;

            setBusy(false);
        }
    }


    // =====================================
    // 8.13 Backend Status
    // =====================================

    const ready = Boolean(

        health &&

        (
            health.mock ||
            health.missing_files.length === 0
        )

    );

    const statusText = !health

        ? 'Offline'

        : health.mock

            ? 'Mock'

            : health.missing_files.length

                ? 'Setup required'

                : 'Ready';


    // =====================================
    // 9. Application UI
    // =====================================

    return (

        <div className="layout">


            {/* =================================
                9.1 Session Sidebar
                ================================= */}

            <aside>

                <h2>CyberMiyako</h2>

                <button
                    type="button"
                    disabled={busy}
                    onClick={() => void newChat()}
                >

                    ＋ 新会话

                </button>


                <div className="sessions">

                    {sessions.map(session => (

                        <div

                            key={session.id}

                            className={

                                'session-item' +

                                (
                                    session.id === sid
                                        ? ' selected'
                                        : ''
                                )
                            }
                        >

                            <div className="session-row">


                                {/* Session title */}

                                <button

                                    type="button"

                                    className="session-title"

                                    disabled={busy}

                                    title={session.title}

                                    aria-current={
                                        session.id === sid
                                            ? 'true'
                                            : undefined
                                    }

                                    onClick={() => {

                                        setOpenMenu(null);

                                        void select(session.id);
                                    }}
                                >

                                    {session.title}

                                </button>


                                {/* Session action menu */}

                                <button

                                    type="button"

                                    className="session-menu-button"

                                    disabled={busy}

                                    aria-label="会话操作"

                                    aria-expanded={
                                        openMenu === session.id
                                    }

                                    onClick={() =>

                                        setOpenMenu(current =>

                                            current === session.id

                                                ? null

                                                : session.id
                                        )
                                    }

                                >

                                    ⋯

                                </button>

                            </div>


                            {openMenu === session.id && (

                                <div className="session-menu">

                                    <button

                                        type="button"

                                        disabled={busy}

                                        onClick={() =>
                                            void renameChat(session)
                                        }

                                    >

                                        重命名

                                    </button>


                                    <button

                                        type="button"

                                        className="delete-action"

                                        disabled={busy}

                                        onClick={() =>
                                            void deleteChat(session)
                                        }

                                    >

                                        删除会话

                                    </button>

                                </div>

                            )}

                        </div>

                    ))}

                </div>


                <button

                    type="button"

                    onClick={() =>

                        setTheme(current =>

                            current === 'light'

                                ? 'dark'

                                : 'light'
                        )
                    }
                >

                    切换主题

                </button>


                <p className="muted">

                    Social Watch · Phase 2

                </p>

            </aside>


            {/* =================================
                9.2 Main Conversation Panel
                ================================= */}

            <main>


                {/* Chat header */}

                <header className="chat-header">

                    <Avatar/>


                    <div className="chat-header-info">

                        <div

                            className="chat-title"

                            title={activeSession?.title}

                        >

                            {
                                activeSession?.title ||
                                'New chat'
                            }

                        </div>


                        <div className="chat-header-meta">

                            Miyako · {

                                health?.mock

                                    ? 'Mock'

                                    : health?.model ||
                                      'Offline'

                            } · Fictional persona

                        </div>

                    </div>


                    <div className="connection-status">

                        <span

                            aria-hidden="true"

                            className={

                                'status-dot ' +

                                (
                                    ready
                                        ? 'online'
                                        : 'offline'
                                )
                            }
                        />

                        <span>

                            {statusText}

                        </span>

                    </div>

                </header>


                {/* Missing persona resources */}

                {health &&
                    health.missing_files.length > 0 && (

                        <details className="notice">

                            <summary>

                                缺少 {

                                    health.missing_files.length

                                } 个 Persona 文件

                                {
                                    health.mock

                                        ? '（Mock 可继续）'

                                        : '（真实模式不可用）'
                                }

                            </summary>

                            {health.missing_files.map(file => (

                                <div key={file}>

                                    {file}

                                </div>

                            ))}

                        </details>

                    )}


                {/* =================================
                    9.3 Conversation History
                    ================================= */}

                <div className="conversation-shell">

                    <section

                        className="conversation"

                        ref={conversationRef}

                        onScroll={handleConversationScroll}

                        aria-label="聊天记录"

                        aria-busy={streaming}

                    >

                        <div className="conversation-inner">


                            {!messages.length && (

                                <p className="muted">

                                    {busy

                                        ? '正在加载会话…'

                                        : '开始一个新会话。'
                                    }

                                </p>

                            )}


                            {messages.map((message, index) => (

                                <MessageView

                                    key={

                                        message.id ??

                                        (
                                            'pending-' +
                                            sid +
                                            '-' +
                                            index
                                        )
                                    }

                                    message={message}

                                    streaming={

                                        streaming &&

                                        message.id === undefined &&

                                        message.role === 'assistant' &&

                                        index === messages.length - 1
                                    }

                                />

                            ))}

                        </div>

                    </section>


                    {/* Scroll to latest messages */}

                    {showScrollButton && (

                        <button

                            type="button"

                            className="scroll-bottom-button"

                            title="返回最新消息"

                            aria-label="返回最新消息"

                            onClick={() =>

                                scrollToBottom('auto')
                            }

                        >

                            ↓

                        </button>

                    )}

                </div>


                {/* =================================
                    9.4 Error Notification
                    ================================= */}

                {error && (

                    <div
                        role="alert"
                        className="notice"
                    >

                        {error}

                    </div>

                )}


                {/* =================================
                    9.5 Message Composer
                    ================================= */}

                <form

                    onSubmit={event => {

                        event.preventDefault();

                        void send();
                    }}

                >

                    <textarea

                        aria-label="消息"

                        value={draft}

                        onChange={event =>

                            setDraft(event.target.value)
                        }

                        placeholder="输入消息…"

                        maxLength={12000}

                        onKeyDown={event => {

                            if (

                                event.key === 'Enter' &&

                                !event.shiftKey &&

                                !event.nativeEvent.isComposing &&

                                event.keyCode !== 229

                            ) {

                                event.preventDefault();

                                void send();
                            }
                        }}

                    />


                    {streaming ? (

                        <button

                            type="button"

                            onClick={() =>
                                controller.current?.abort()
                            }

                        >

                            停止

                        </button>

                    ) : (

                        <button

                            type="submit"

                            disabled={

                                busy ||

                                !sid ||

                                !draft.trim()
                            }

                        >

                            发送

                        </button>

                    )}

                </form>

            </main>

        </div>
    );
}


// =========================================
// 10. React Entry Point
// =========================================

createRoot(
    document.getElementById('root')!
).render(
    <App/>
);
