/** الهوية من ملف الرموز وحده، وتباينها محسوب في المظهرين (WCAG 2.1: 1.4.3 و 1.4.11). */
import { describe, expect, it } from "vitest";
import tokens from "../diwan/tokens.css?raw";
import diwan from "../diwan/diwan.css?raw";
import legacy from "../styles.css?raw";
import main from "../main.tsx?raw";

const plain = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const block = (css: string, selector: string) => {
  const at = plain(css).indexOf(`${selector} {`);
  return at < 0 ? "" : plain(css).slice(at, plain(css).indexOf("}", at));
};
const declared = (css: string) =>
  Object.fromEntries([...css.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1] as string, (m[2] as string).trim()]));
const modes = { light: declared(block(tokens, '[data-theme="light"]')), dark: declared(block(tokens, '[data-theme="dark"]')) };

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y) as [number, number];
  return (high + 0.05) / (low + 0.05);
}

/** نص على خلفية: 4.5 على الأقل. */
const TEXT: [string, string][] = [
  ...["ground", "surface", "surface-raised"].flatMap((bg): [string, string][] => [["ink", bg], ["ink-muted", bg], ["link", bg]]),
  ["action", "surface"], ["action", "ground"], ["on-action", "action"], ["on-off", "off"],
  ["on-frame", "frame"], ["on-frame-muted", "frame"], ["on-frame", "frame-raised"],
  ["on-wait", "wait"], ["on-wait-soft", "wait-soft"], ["on-done", "done"], ["on-moving", "moving"], ["on-idle", "idle"],
  ["on-good-soft", "good-soft"], ["on-bad-soft", "bad-soft"],
];
/** حد حقل أو حلقة تركيز: 3 على الأقل. */
const EDGES: [string, string][] = [
  ["edge", "surface"], ["edge", "ground"], ["focus", "surface"], ["focus", "ground"], ["focus", "surface-raised"],
  ["focus-frame", "frame"], ["focus-frame", "frame-raised"],
];

describe("رموز الديوان", () => {
  it("المظهران يعرّفان الأسماء نفسها بألوان سداسية", () => {
    expect(Object.keys(modes.dark)).toEqual(Object.keys(modes.light));
    expect(Object.keys(modes.light).length).toBeGreaterThan(20);
    for (const mode of Object.values(modes))
      for (const [name, value] of Object.entries(mode)) if (name.startsWith("--c-")) expect([name, value]).toEqual([name, expect.stringMatching(/^#[0-9a-f]{6}$/)]);
  });

  it.each(["light", "dark"] as const)("تباين AA محسوب لكل زوج: %s", (name) => {
    const short = (pairs: [string, string][], least: number) =>
      pairs.map(([a, b]) => [a, b, ratio(modes[name][`--c-${a}`] ?? "", modes[name][`--c-${b}`] ?? "")] as const).filter(([, , r]) => !(r >= least));
    expect(short(TEXT, 4.5)).toEqual([]);
    expect(short(EDGES, 3)).toEqual([]);
  });

  it("كل قاعدة تجمع لون نص وخلفية، زوجها مفحوص", () => {
    const pairs = [...plain(diwan).matchAll(/\{([^{}]*)\}/g)].flatMap(([, body = ""]) => {
      const fg = /(?:^|[;\s])color: var\(--c-([\w-]+)\)/.exec(body)?.[1];
      const bg = /background(?:-color)?: var\(--c-([\w-]+)\)/.exec(body)?.[1];
      return fg && bg ? [`${fg}/${bg}`] : [];
    });
    expect(pairs.length).toBeGreaterThan(5);
    const checked = new Set(TEXT.map((p) => p.join("/")));
    expect(pairs.filter((p) => !checked.has(p))).toEqual([]);
  });
});

describe("تغيير الهوية من ملف الرموز وحده", () => {
  const COLOUR = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|color)\(|:\s*(?:white|black|red|green|blue|gr[ae]y|orange|yellow)\b/;
  const sources = import.meta.glob("../diwan/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

  it("لا لون ولا خط ولا نمط مضمّن خارجه", () => {
    expect(plain(diwan)).not.toMatch(COLOUR);
    expect(plain(diwan)).not.toMatch(/font-family:(?!\s*(?:var|inherit))/);
    expect(Object.keys(sources).length).toBeGreaterThan(4);
    for (const [file, text] of Object.entries(sources)) {
      expect([file, /style=\{/.test(text)]).toEqual([file, false]);
      expect([file, /["'`]#[0-9a-fA-F]{3,8}["'`]/.test(text)]).toEqual([file, false]);
    }
  });

  it("كل متغير مستعمل معرّف، والملف محمّل قبل مستعمليه", () => {
    const known = new Set([...Object.keys(declared(tokens)), ...Object.keys(modes.light)]);
    const used = [...plain(diwan).matchAll(/var\((--[\w-]+)\)/g)].map((m) => m[1] as string);
    expect([...new Set(used)].filter((v) => !known.has(v))).toEqual([]);
    expect(main).toMatch(/tokens\.css";\nimport "\.\/styles\.css";\nimport "\.\/diwan\/diwan\.css"/);
  });

  it("ألوان الشاشات القائمة متغيرات كلها، ويأخذها الديوان من الرموز", () => {
    const root = block(legacy, ":root");
    expect(plain(legacy).replace(root, "")).not.toMatch(COLOUR);
    const mapped = declared(block(diwan, '[data-shell="diwan"]'));
    expect(Object.keys(mapped).sort()).toEqual(Object.keys(declared(root)).sort());
    for (const value of Object.values(mapped)) expect(value).toMatch(/^var\(--c-/);
  });

  it("الاتجاه بخصائص منطقية، والحركة تتوقف مع تقليلها", () => {
    expect(plain(diwan)).not.toMatch(/(?:margin|padding|border)-(?:left|right)|(?:^|[\s;{])(?:left|right):|text-align:\s*(?:left|right)/);
    expect(diwan).toMatch(/prefers-reduced-motion: reduce/);
  });
});
