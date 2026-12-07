/* 사용자 호칭(U16). 서버 shared_memory/user_profile.py 와 같은 규칙.
 * 화면 글은 '사장님'으로 써 두고 say() 로 바꾼다. 뒤 조사(이/가·은/는·을/를·과/와)는 받침에 맞춘다.
 * main.tsx 가 그리기 전에 loadTitle() 로 한 번 읽는다. */

let TITLE = '사용자';
let SET = false;

const PAIR: Record<string, [string, string]> = {
  이: ['이', '가'], 은: ['은', '는'], 을: ['을', '를'], 과: ['과', '와'],
};

function batchim(word: string): boolean {
  const c = word.charCodeAt(word.length - 1);
  if (c >= 0xac00 && c <= 0xd7a3) return (c - 0xac00) % 28 !== 0;
  return '013678'.includes(word.slice(-1));
}

/** 지금 호칭. 정하지 않았으면 '사용자'. */
export function title(): string { return TITLE; }

/** 대화에서 내 말 옆에 붙는 이름. 호칭을 정하지 않았으면 '나'. */
export function me(): string { return SET ? TITLE : '나'; }

/** 글 속 '사장님'(과 붙은 조사)을 지금 호칭으로. */
export function say(text: string): string {
  if (TITLE === '사장님' || !text.includes('사장님')) return text;
  return text.replace(/사장님(이|은|을|과)?(?![가-힣])|사장님(?=[가-힣])/g, (_m, p?: string) => {
    if (!p) return TITLE;
    const [a, b] = PAIR[p];
    return TITLE + (batchim(TITLE) ? a : b);
  });
}

export function setTitle(t: string, set = true): void {
  TITLE = t || '사용자';
  SET = set;
}

export async function loadTitle(): Promise<void> {
  try {
    const ctl = new AbortController();
    const timer = window.setTimeout(() => ctl.abort(), 2000);
    const r = await fetch('/api/profile', { signal: ctl.signal });
    window.clearTimeout(timer);
    if (r.ok) {
      const d = await r.json() as { title?: string; set?: boolean };
      setTitle(d.title || '사용자', !!d.set);
    }
  } catch { /* 서버가 아직이면 기본값 */ }
}
