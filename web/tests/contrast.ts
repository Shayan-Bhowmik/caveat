import type { Page } from "@playwright/test";

/**
 * Text with too little contrast (WCAG AA), measured on the real pixels behind it, screen by screen.
 * Axe can't judge text on a gradient or a picture, and most cards here have one.
 */
export async function weakText(page: Page): Promise<string[]> {
  const found = new Set<string>();
  const { height, whole } = await page.evaluate(() => ({
    height: innerHeight,
    whole: document.documentElement.scrollHeight,
  }));
  let measured = 0;
  for (let top = 0; top < whole; top += Math.round(height * 0.7)) {
    await page.evaluate((top) => scrollTo(0, top), top);
    await page.waitForFunction(() =>
      [...document.images]
        .filter((image) => {
          const { top, bottom } = image.getBoundingClientRect();
          return bottom > 0 && top < innerHeight;
        })
        .every((image) => image.complete),
    );
    await page.waitForTimeout(150); // The tour changes a moment after the scrolling.
    const lines = await page.evaluate(visibleText);
    const hide = await page.addStyleTag({
      content:
        "* { color: transparent !important; text-shadow: none !important; -webkit-text-fill-color: transparent !important }" +
        // Text that slides under the menu passes through its shadow. At the top of the page it rests.
        (top > 0 ? "header { box-shadow: none !important }" : ""),
    });
    const picture = (await page.screenshot({ scale: "css" })).toString("base64");
    await hide.evaluate((style) => (style as Element).remove());
    for (const weak of await page.evaluate(judge, { picture, lines })) found.add(weak);
    measured += lines.length;
  }
  if (measured < 20) throw new Error(`Only ${measured} pieces of text were measured`);
  return [...found];
}

type Line = {
  text: string;
  color: number[];
  opacity: number;
  needed: number;
  box: [number, number, number, number];
};

/** Runs in the page. Every piece of text that can be seen now and isn't covered. */
function visibleText(): Line[] {
  const found: Line[] = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const parent = node.parentElement!;
    const text = node.textContent!.trim();
    if (!text || !parent.checkVisibility({ visibilityProperty: true })) continue;
    if (parent.closest("button:disabled, [aria-hidden=true], svg, script, style")) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const box = range.getClientRects()[0];
    if (!box || box.width < 2 || box.top < 0 || box.bottom > innerHeight) continue;
    const corners = [0.02, 0.5, 0.98].flatMap((x) => [0.01, 0.99].map((y) => [x, y]));
    const covered = corners.some(([x, y]) => {
      const top = document.elementFromPoint(box.x + box.width * x, box.y + box.height * y);
      return !top || !parent.contains(top);
    });
    if (covered) continue;
    let opacity = 1;
    for (let up: Element | null = parent; up; up = up.parentElement)
      opacity *= Number(getComputedStyle(up).opacity);
    const style = getComputedStyle(parent);
    const color = style.color.match(/[\d.]+/g)!.map(Number);
    if (opacity < 0.05 || color[3] === 0) continue; // Closed bubbles, and a headline made of gradient.
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    found.push({
      text: text.slice(0, 40),
      color,
      opacity,
      needed: large ? 3 : 4.5,
      box: [box.x, box.y, Math.max(1, box.width), Math.max(1, box.height)],
    });
  }
  return found;
}

/** Runs in the page, with a picture of the same screen without its text. */
async function judge({ picture, lines }: { picture: string; lines: Line[] }) {
  const bytes = Uint8Array.from(atob(picture), (c) => c.charCodeAt(0));
  const image = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
  const pen = new OffscreenCanvas(image.width, image.height).getContext("2d")!;
  pen.drawImage(image, 0, 0);
  const light = (rgb: number[]) => {
    const [r, g, b] = rgb.map((value) => {
      const share = value / 255;
      return share <= 0.04045 ? share / 12.92 : ((share + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  return lines.flatMap(({ text, color, opacity, needed, box }) => {
    const { data } = pen.getImageData(...box);
    const ratios = [];
    for (let i = 0; i < data.length; i += 4 * 37) {
      const behind = [data[i], data[i + 1], data[i + 2]];
      const front = behind.map((value, k) => color[k] * opacity + value * (1 - opacity));
      const [low, high] = [light(front), light(behind)].sort((a, b) => a - b);
      ratios.push((high + 0.05) / (low + 0.05));
    }
    // A tenth may be worse, such as a seam or an edge that the box of the text just touches.
    const usual = ratios.sort((a, b) => a - b)[Math.floor(ratios.length / 10)];
    return usual < needed - 0.05 ? [`${usual.toFixed(2)} instead of ${needed}: ${text}`] : [];
  });
}
