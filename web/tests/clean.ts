import { expect, type Page, test as base } from "@playwright/test";

/**
 * Every test also fails on a console error, a failed file or a request to another website.
 * With `outside`, the test answers those requests itself, and may answer them with an error.
 */
export const test = base.extend<{ clean: void; outside: boolean }>({
  outside: [false, { option: true }],
  clean: [
    async ({ page, baseURL, outside }, use) => {
      const problems: string[] = [];
      const answered = (url: string) => outside && !url.startsWith(baseURL!);
      page.on("console", (message) => {
        if (message.type() === "error" && !answered(message.location().url))
          problems.push(message.text());
      });
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("request", (request) => {
        const url = request.url();
        if (url.startsWith("http") && !url.startsWith(baseURL!) && !outside)
          problems.push(`asked for ${url}`);
      });
      page.on("response", (response) => {
        if (response.status() >= 400 && !answered(response.url()))
          problems.push(`${response.status()} ${response.url()}`);
      });
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

export const PAGES = ["/", "/how-it-works", "/playground", "/benchmark", "/get-started"];

export const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
