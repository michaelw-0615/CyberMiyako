import React, { useEffect, useState } from 'react';

export type Attachment = {
    id: string;
    filename: string;
    mime_type: string;
    size_bytes: number;
    sha256: string;
};

export const ACCEPT = '.png,.jpg,.jpeg,.webp,.pdf,.txt,.md';
const EXTENSIONS = new Set(ACCEPT.split(','));
const MIB = 1024 * 1024;

export function combinedFiles(previous: File[], incoming: File[]): File[] {
    const files = [...previous, ...incoming];
    if (files.length > 4) throw new Error('Attach at most 4 files per message.');
    if (files.reduce((n, f) => n + f.size, 0) > 12 * MIB)
        throw new Error('Attachments exceed the 12 MiB total limit.');
    for (const file of files) {
        const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
        if (!EXTENSIONS.has(ext)) throw new Error('Unsupported file type: ' + file.name);
        if (!file.size || file.size > 8 * MIB) throw new Error('File must be 1 byte to 8 MiB.');
        if ((ext === '.txt' || ext === '.md') && file.size > 256 * 1024)
            throw new Error('Text files must be at most 256 KiB.');
    }
    return files;
}

export function encodeFile(file: File): Promise<{filename: string; data: string}> {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error('Unable to read ' + file.name));
        reader.onabort = () => reject(new Error('File read cancelled.'));
        reader.onload = () => {
            const result = String(reader.result);
            resolve({filename: file.name, data: result.slice(result.indexOf(',') + 1)});
        };
        reader.readAsDataURL(file);
    });
}

function DraftPreview({file}: {file: File}) {
    const [url, setUrl] = useState('');
    useEffect(() => {
        if (!/\.(png|jpe?g|webp)$/i.test(file.name)) return;
        const src = URL.createObjectURL(file);
        setUrl(src);
        return () => URL.revokeObjectURL(src);
    }, [file]);
    return url ? <img src={url} alt="" /> : <span aria-hidden="true">File</span>;
}

export function DraftAttachments({files, remove, disabled}:
    {files: File[]; remove: (i: number) => void; disabled: boolean}) {
    if (!files.length) return null;
    return <div className="chat-attachment-list" aria-label="Selected attachments">
        {files.map((file, i) => <div className="chat-attachment-chip" key={i}>
            <DraftPreview file={file} />
            <span title={file.name}>{file.name}</span>
            <button type="button" disabled={disabled} aria-label={'Remove ' + file.name}
                onClick={() => remove(i)}>×</button>
        </div>)}
    </div>;
}

export function SavedAttachments({sid, files}:
    {sid: string; files?: Attachment[]}) {
    if (!files?.length) return null;
    return <div className="chat-attachment-list saved-attachments">
        {files.map(file => {
            const url = '/api/sessions/' + encodeURIComponent(sid) +
                '/attachments/' + encodeURIComponent(file.id);
            return <a className="chat-attachment-chip" key={file.id} href={url}
                target="_blank" rel="noopener noreferrer"
                download={file.mime_type.startsWith('image/') ? undefined : file.filename}>
                {file.mime_type.startsWith('image/') && <img src={url} alt={file.filename} loading="lazy" />}
                <span title={file.filename}>{file.filename}</span>
            </a>;
        })}
    </div>;
}
