/** 도움말 주제와 여는 길(12-10, S8). 이름은 서버 HELP_DOCS 와 같다. */
export type HelpTopic = 'start' | 'freellmapi' | 'wiki' | 'hermes' | 'faq';

export const HELP_TOPICS: { id: HelpTopic; label: string }[] = [
  { id: 'start', label: '처음 1시간' },
  { id: 'freellmapi', label: '무료 클라우드 키 받기' },
  { id: 'wiki', label: '위키에 자료 넣기' },
  { id: 'hermes', label: '보보에 도구 붙이기' },
  { id: 'faq', label: '자주 막히는 것' },
];

export const HELP_EVENT = 'mt:help';

/** 어디서든 도움말을 연다(App 이 듣는다). 처음 설정 창 같은 다른 창 안에서도 부른다. */
export function openHelp(topic: HelpTopic = 'start'): void {
  window.dispatchEvent(new CustomEvent(HELP_EVENT, { detail: topic }));
}
