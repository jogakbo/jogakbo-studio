/* 조각보 표지 — 실 한 줄로 묶은 보자기 (2026-12-03).
 *
 * 원본은 D:/jogakbo/brand/jogakbo-icon.svg. 같은 그림이 index.html 의
 * 파비콘(data URI)에도 있다. 고치면 둘 다 고친다.
 */
export const BRAND = { tile: '#6c9cd6', ink: '#fbf0dd' };

export default function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 512 512" aria-hidden="true" style={{ display: 'block', flexShrink: 0 }}>
      <rect width="512" height="512" rx="140" fill={BRAND.tile} />
      <path transform="translate(256 264) scale(.84) translate(-257 -250)" fill="none" stroke={BRAND.ink} strokeWidth="60"
            strokeLinecap="round" strokeLinejoin="round" d="M 176 104 C 206 142 262 162 322 178 C 394 198 422 232 420 306 C 418 396 372 424 250 422 C 132 420 90 388 94 296 C 98 222 130 196 196 176 C 262 156 318 126 348 78" />
    </svg>
  );
}
