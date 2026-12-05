import type { ReactNode } from 'react';

// يعرض مجموعة صغيرة مقصودة من تنسيقات Markdown المضمنة كعناصر React لا HTML.
// لا تصبح الروابط قابلة للنقر إلا لعناوين HTTP(S) صريحة؛ وتبقى بقية الرموز
// نصًا عاديًا لتجنب تفسير HTML غير الآمن.
function inline(text: string): ReactNode[] {
  const expression = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\[[^\]]+\]\([^)]+\)|\*[^*\n]+\*)/g;
  const pieces: ReactNode[] = [];
  let cursor = 0;
  for (const match of text.matchAll(expression)) {
    const index = match.index ?? 0;
    if (index > cursor) pieces.push(text.slice(cursor, index));
    const token = match[0];
    const key = `${index}-${token}`;
    if (token.startsWith('**') || token.startsWith('__')) pieces.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith('`')) pieces.push(<code key={key}>{token.slice(1, -1)}</code>);
    else if (token.startsWith('[')) {
      const link = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      const url = link?.[2] ?? '';
      if (/^https?:\/\//i.test(url)) pieces.push(<a key={key} href={url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">{link?.[1]}</a>);
      else pieces.push(token);
    } else pieces.push(<em key={key}>{token.slice(1, -1)}</em>);
    cursor = index + token.length;
  }
  if (cursor < text.length) pieces.push(text.slice(cursor));
  return pieces;
}

// تقسيم بسيط لصفوف الجداول يزيل الأنابيب الطرفية الاختيارية والمسافات مع
// الاحتفاظ بالخلايا الفارغة.
function cells(line: string) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim());
}

/**
 * يحول صيغ الكتل المدعومة (الشفرة والعناوين والجداول والقوائم والاقتباسات
 * والفواصل والفقرات) إلى عناصر React دلالية. ليس محلل Markdown كاملًا؛
 * وتبقى الصيغ غير المعروفة نصًا عاديًا.
 */
export function AdvisorMarkdown({ content }: { content: string }) {
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  // معالجة كتلة واحدة كل مرة؛ يتقدم i داخل أسطر الكتلة للحفاظ على ترتيب
  // المصدر ومنع إعادة استخدام الفواصل.
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (line.trim().startsWith('```')) {
      // لا تطبق التنسيقات المضمنة على الشفرة المحاطة بسياج كي تظهر محارفها
      // حرفيًا؛ ولا يُفسر اسم اللغة الاختياري.
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={blocks.length}><code>{code.join('\n')}</code></pre>);
      continue;
    }
    if (/^#{1,3}\s/.test(line)) {
      const level = line.match(/^#+/)?.[0].length ?? 2;
      const value = line.replace(/^#{1,3}\s+/, '');
      blocks.push(level === 1 ? <h1 key={blocks.length}>{inline(value)}</h1> : level === 2 ? <h2 key={blocks.length}>{inline(value)}</h2> : <h3 key={blocks.length}>{inline(value)}</h3>);
      i++; continue;
    }
    if (i + 1 < lines.length && line.includes('|') && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1])) {
      // يشير صف الأنابيب متبوعًا بصف الفواصل إلى جدول. تعرض الخلايا الناقصة
      // فارغة، ويعالج CSS التمرير عند تجاوز العرض.
      const headings = cells(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(cells(lines[i++]));
      blocks.push(<div className="table-wrap" key={blocks.length}><table><thead><tr>{headings.map((heading, index) => <th key={index}>{inline(heading)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headings.map((_, cellIndex) => <td key={cellIndex}>{inline(row[cellIndex] ?? '')}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      // تجمع علامات القائمة المتتالية في قائمة دلالية مرتبة أو غير مرتبة.
      const ordered = /^\s*\d+\.\s+/.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*+]|\d+\.)\s+/, ''));
      const children = items.map((item, index) => <li key={index}>{inline(item)}</li>);
      blocks.push(ordered ? <ol key={blocks.length}>{children}</ol> : <ul key={blocks.length}>{children}</ul>);
      continue;
    }
    if (/^>\s?/.test(line)) {
      // تجمع الأسطر المتتالية التي تبدأ بعلامة اقتباس في كتلة اقتباس واحدة.
      const quotes: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) quotes.push(lines[i++].replace(/^>\s?/, ''));
      blocks.push(<blockquote key={blocks.length}>{quotes.map((quote, index) => <p key={index}>{inline(quote)}</p>)}</blockquote>);
      continue;
    }
    if (/^---+$/.test(line.trim())) { blocks.push(<hr key={blocks.length} />); i++; continue; }
    const paragraph: string[] = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !/^(\s*([-*+]|\d+\.)\s+|#{1,3}\s|>\s?|```)/.test(lines[i]) && !(i + 1 < lines.length && lines[i].includes('|') && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1]))) paragraph.push(lines[i++]);
    blocks.push(<p key={blocks.length}>{paragraph.map((part, index) => <span key={index}>{index > 0 && <br />}{inline(part)}</span>)}</p>);
  }
  return <div className="markdown">{blocks}</div>;
}