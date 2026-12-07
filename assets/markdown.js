// Render the generated specification without trusting Markdown as HTML.
// All document text is inserted through textContent/text nodes.
(function () {
  'use strict';

  function element(tag, parent, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    parent.appendChild(node);
    return node;
  }

  function safeUrl(value, image) {
    try {
      const url = new URL(value.replace(/^<|>$/g, ''), window.location.href);
      if (url.protocol === 'https:' || url.protocol === 'http:' || (!image && url.protocol === 'mailto:'))
        return url.href;
    } catch (_) { /* Leave an unsafe or malformed link as ordinary text. */ }
    return null;
  }

  function wordCharacter(character) {
    return Boolean(character) && /[\p{L}\p{N}]/u.test(character);
  }

  function appendInline(source, parent) {
    let position = 0;
    let plain = '';
    function flush() {
      if (plain) parent.appendChild(document.createTextNode(plain));
      plain = '';
    }
    while (position < source.length) {
      const rest = source.slice(position);
      if (rest[0] === '\\' && rest.length > 1 && /[\\`*_{}\[\]()#+.!~>|-]/.test(rest[1])) {
        plain += rest[1];
        position += 2;
        continue;
      }
      if (rest[0] === '`') {
        const opener = /^`+/.exec(rest)[0];
        const close = source.indexOf(opener, position + opener.length);
        if (close !== -1) {
          flush();
          element('code', parent).textContent = source.slice(position + opener.length, close).replace(/\n/g, ' ');
          position = close + opener.length;
          continue;
        }
      }
      const link = /^(!?)\[([^\]]+)\]\((<[^>]+>|[^\s)]+)(?:\s+"[^"]*")?\)/.exec(rest);
      if (link) {
        const address = safeUrl(link[3], Boolean(link[1]));
        if (address) {
          flush();
          if (link[1]) {
            const img = element('img', parent);
            img.src = address;
            img.alt = link[2];
            img.loading = 'lazy';
          } else {
            const anchor = element('a', parent);
            anchor.href = address;
            anchor.rel = 'noopener noreferrer';
            appendInline(link[2], anchor);
          }
          position += link[0].length;
          continue;
        }
      }
      const autolink = /^<(https?:\/\/[^\s>]+|mailto:[^\s>]+)>/.exec(rest);
      if (autolink) {
        flush();
        const anchor = element('a', parent);
        anchor.href = autolink[1];
        anchor.rel = 'noopener noreferrer';
        anchor.textContent = autolink[1];
        position += autolink[0].length;
        continue;
      }
      let emphasis = false;
      for (const [marker, tag] of [['**', 'strong'], ['__', 'strong'], ['~~', 'del'], ['*', 'em'], ['_', 'em']]) {
        if (!rest.startsWith(marker) || !rest[marker.length] || /\s/.test(rest[marker.length])) continue;
        // As in CommonMark, an underscore inside a word (CryptHash_AlgorithmInstance.c) is not emphasis.
        const underscore = marker[0] === '_';
        if (underscore && wordCharacter(source[position - 1])) continue;
        let close = source.indexOf(marker, position + marker.length);
        while (underscore && close > 0 && wordCharacter(source[close + marker.length])) close = source.indexOf(marker, close + 1);
        if (close <= position + marker.length || /\s/.test(source[close - 1])) continue;
        flush();
        appendInline(source.slice(position + marker.length, close), element(tag, parent));
        position = close + marker.length;
        emphasis = true;
        break;
      }
      if (emphasis) continue;
      if (rest[0] === '\n') {
        if (plain.endsWith('  ')) {
          plain = plain.slice(0, -2);
          flush();
          element('br', parent);
        } else plain += ' ';
      } else plain += rest[0];
      position++;
    }
    flush();
  }

  function cells(line) {
    const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
    const result = [];
    let current = '';
    for (let i = 0; i < trimmed.length; i++) {
      if (trimmed[i] === '\\' && trimmed[i + 1] === '|') {
        current += '|';
        i++;
      } else if (trimmed[i] === '|') {
        result.push(current.trim());
        current = '';
      } else current += trimmed[i];
    }
    result.push(current.trim());
    return result;
  }

  function tableAlignment(line) {
    const parts = cells(line);
    return parts.length > 1 && parts.every(part => /^:?-{3,}:?$/.test(part))
      ? parts.map(part => part.startsWith(':') && part.endsWith(':') ? 'center' : part.endsWith(':') ? 'right' : 'left')
      : null;
  }

  function listMarker(line) {
    const match = /^( {0,3})([-+*]|\d+[.)]) +(.+)?$/.exec(line);
    return match && { indent: match[1].length, ordered: /^\d/.test(match[2]),
      start: parseInt(match[2], 10) || 1, content: match[3] || '' };
  }

  function isBlockStart(lines, index) {
    const line = lines[index] || '';
    return /^ {0,3}(#{1,6}\s|```|~~~|>|(?:[-*_]\s*){3,}$)/.test(line) ||
      Boolean(listMarker(line)) || (line.includes('|') && tableAlignment(lines[index + 1] || ''));
  }

  function renderBlocks(lines, parent) {
    for (let index = 0; index < lines.length;) {
      const line = lines[index];
      if (!line.trim()) { index++; continue; }

      const fence = /^ {0,3}(`{3,}|~{3,})([^`]*)$/.exec(line);
      if (fence) {
        const opening = fence[1];
        const contents = [];
        index++;
        while (index < lines.length && !new RegExp('^ {0,3}' + opening[0] + '{' + opening.length + ',}\\s*$').test(lines[index]))
          contents.push(lines[index++]);
        if (index < lines.length) index++;
        const code = element('code', element('pre', parent));
        const language = fence[2].trim().split(/\s+/)[0];
        if (/^[a-zA-Z0-9_+-]+$/.test(language)) code.className = `language-${language}`;
        code.textContent = contents.join('\n');
        continue;
      }

      const heading = /^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$/.exec(line);
      if (heading) {
        appendInline(heading[2], element(`h${heading[1].length}`, parent));
        index++;
        continue;
      }
      if (/^ {0,3}(?:\*\s*){3,}$|^ {0,3}(?:-\s*){3,}$|^ {0,3}(?:_\s*){3,}$/.test(line)) {
        element('hr', parent);
        index++;
        continue;
      }
      if (/^ {0,3}>/.test(line)) {
        const quoted = [];
        while (index < lines.length && /^ {0,3}>/.test(lines[index]))
          quoted.push(lines[index++].replace(/^ {0,3}> ?/, ''));
        renderBlocks(quoted, element('blockquote', parent));
        continue;
      }
      if (line.includes('|') && index + 1 < lines.length) {
        const align = tableAlignment(lines[index + 1]);
        if (align && cells(line).length === align.length) {
          const table = element('table', element('div', parent, 'markdown-table-wrap'));
          const header = element('tr', element('thead', table));
          cells(line).forEach((value, column) => {
            const th = element('th', header);
            th.style.textAlign = align[column];
            appendInline(value, th);
          });
          index += 2;
          const body = element('tbody', table);
          while (index < lines.length && lines[index].includes('|') && lines[index].trim()) {
            const row = element('tr', body);
            const values = cells(lines[index++]);
            align.forEach((direction, column) => {
              const td = element('td', row);
              td.style.textAlign = direction;
              appendInline(values[column] || '', td);
            });
          }
          continue;
        }
      }
      const first = listMarker(line);
      if (first) {
        const list = element(first.ordered ? 'ol' : 'ul', parent);
        if (first.ordered && first.start !== 1) list.start = first.start;
        while (index < lines.length) {
          const marker = listMarker(lines[index]);
          if (!marker || marker.indent !== first.indent || marker.ordered !== first.ordered) break;
          const item = [marker.content];
          index++;
          while (index < lines.length) {
            const next = lines[index];
            const nextMarker = listMarker(next);
            if (nextMarker && nextMarker.indent === first.indent) break;
            if (!next.trim()) {
              if (index + 1 < lines.length && /^\s+\S/.test(lines[index + 1])) {
                item.push(''); index++; continue;
              }
              break;
            }
            const spaces = /^( *)/.exec(next)[1].length;
            if (spaces <= first.indent) break;
            item.push(next.slice(Math.min(spaces, first.indent + 2)));
            index++;
          }
          renderBlocks(item, element('li', list));
          while (index < lines.length && !lines[index].trim()) index++;
        }
        continue;
      }
      if (/^( {4}|\t)/.test(line)) {
        const contents = [];
        while (index < lines.length && (/^( {4}|\t)/.test(lines[index]) || !lines[index].trim()))
          contents.push(lines[index++].replace(/^( {4}|\t)/, ''));
        element('code', element('pre', parent)).textContent = contents.join('\n').trimEnd();
        continue;
      }
      if (index + 1 < lines.length && /^ {0,3}(=+|-+)\s*$/.test(lines[index + 1])) {
        appendInline(line.trim(), element(lines[index + 1].trim()[0] === '=' ? 'h1' : 'h2', parent));
        index += 2;
        continue;
      }
      const paragraph = [line.trim()];
      index++;
      while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index))
        paragraph.push(lines[index++].trim());
      appendInline(paragraph.join('\n'), element('p', parent));
    }
  }

  window.renderMarkdown = function (source, container) {
    const fragment = document.createDocumentFragment();
    renderBlocks(String(source).replace(/\r\n?/g, '\n').replace(/\t/g, '    ').split('\n'), fragment);
    container.replaceChildren(fragment);
  };
}());
