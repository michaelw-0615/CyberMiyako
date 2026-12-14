import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';

const source = readFileSync(new URL('../src/chatLinks.ts', import.meta.url), 'utf8');
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { remarkCjkAutolinks } = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'));
const processor = unified().use(remarkParse).use(remarkGfm).use(remarkCjkAutolinks);
function nodes(text) {
    return processor.runSync(processor.parse(text), { value: text }).children[0].children;
}
const text = '参见 https://example.com/a，另一个：https://example.com/b。结束';
const result = nodes(text);
assert.deepEqual(result.filter(n => n.type === 'link').map(n => n.url), ['https://example.com/a', 'https://example.com/b']);
assert.equal(result.map(n => n.type === 'link' ? n.children[0].value : n.value).join(''), text);
assert.equal(nodes('[中文](https://example.com/路径，内容)')[0].url, 'https://example.com/路径，内容');
assert.equal(nodes('`https://example.com/a，正文`')[0].type, 'inlineCode');
assert.equal(nodes('https://example.com/a?x=1&y=2')[0].url, 'https://example.com/a?x=1&y=2');
console.log('Chat autolink regression tests passed.');
