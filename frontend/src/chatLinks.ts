import type { Root, Parent, Link, Text } from 'mdast';
import type { VFile } from 'vfile';

// GFM literal autolinks accept full-width punctuation as URL characters.
// Only repair bare URLs; preserve explicitly authored Markdown links,
// angle-bracket autolinks and code spans.
export function remarkCjkAutolinks() {
    return (tree: Root, file: VFile) => {
        const source = String(file.value);
        const boundary = /[，。！？；：、（）【】《》「」『』]/u;

        function walk(parent: Parent) {
            for (let i = 0; i < parent.children.length; i++) {
                const node = parent.children[i];
                if (node.type === 'link' && node.position) {
                    const start = node.position.start.offset;
                    const end = node.position.end.offset;
                    if (start === undefined || end === undefined) continue;
                    const raw = source.slice(start, end);
                    if (!/^(?:https?:\/\/|www\.)/i.test(raw) || !boundary.test(raw)) continue;
                    const parts: (Link | Text)[] = [];
                    const pattern = /(?:https?:\/\/|www\.)[^\s，。！？；：、（）【】《》「」『』]+/giu;
                    let cursor = 0;
                    for (const match of raw.matchAll(pattern)) {
                        const index = match.index!;
                        if (index > cursor) parts.push({ type: 'text', value: raw.slice(cursor, index) });
                        const url = match[0].replace(/[.,;!?]+$/u, '');
                        if (!url) continue;
                        parts.push({
                            type: 'link',
                            url: /^www\./i.test(url) ? 'http://' + url : url,
                            children: [{ type: 'text', value: url }]
                        });
                        cursor = index + url.length;
                    }
                    if (cursor < raw.length) parts.push({ type: 'text', value: raw.slice(cursor) });
                    if (parts.length) {
                        parent.children.splice(i, 1, ...parts);
                        i += parts.length - 1;
                    }
                } else if ('children' in node) {
                    walk(node as Parent);
                }
            }
        }
        walk(tree);
    };
}
