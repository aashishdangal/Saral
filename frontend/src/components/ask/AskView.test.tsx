import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AskResponse } from "@/api/types";
import { dictionary } from "@/i18n/dictionary";

const push = vi.fn();
let query = "how do I get a passport";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(query ? { q: query } : {}),
}));

import { AskView } from "./AskView";
import { SLOW_AFTER_MS } from "./useAsk";

const t = dictionary.en.ask;

const source = (id: number) => ({
  source_id: id,
  source_url: `https://dofe.gov.np/page-${id}`,
  office_name: `Office ${id}`,
  title: `Page title ${id}`,
  chunk_index: 0,
  crawl_date: "2026-03-01",
});

const answered: AskResponse = {
  question: "q",
  lang: "en",
  status: "answered",
  from_cache: false,
  reason: "",
  claims: [
    { text: "Apply at the passport office.", source_ids: [1] },
    { text: "Bring your citizenship certificate.", source_ids: [1, 2] },
  ],
  sources: [source(1), source(2)],
  help_links: [],
};

function respond(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

function renderView(lang: "en" | "ne" = "en") {
  return render(<AskView lang={lang} t={dictionary[lang].ask} reportLabel={dictionary[lang].report.link} />);
}

beforeEach(() => {
  query = "how do I get a passport";
  push.mockReset();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("AskView", () => {
  it("shows the question as the page heading and a loading message while waiting", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderView();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("how do I get a passport");
    expect(screen.getByRole("status")).toHaveTextContent(t.loading);
  });

  it("says the service is waking up when the reply is slow", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderView();
    await act(() => vi.advanceTimersByTimeAsync(SLOW_AFTER_MS - 100));
    expect(screen.getByRole("status")).toHaveTextContent(t.loading);
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(screen.getByRole("status")).toHaveTextContent(t.loadingSlow);
  });

  it("shows claims with numbered links to receipts that show office and collection date", async () => {
    respond(200, answered);
    renderView();
    expect(await screen.findByText(/Apply at the passport office\./)).toBeInTheDocument();
    const second = screen.getByText(/Bring your citizenship certificate\./).closest("p")!;
    const links = Array.from(second.querySelectorAll("a")).map((a) => a.getAttribute("href"));
    expect(links).toEqual(["#source-1", "#source-2"]);
    const receipt = document.getElementById("source-2")!;
    expect(receipt).toHaveTextContent("Office 2");
    expect(receipt).toHaveTextContent("Page title 2");
    expect(receipt).toHaveTextContent("2026-03-01");
    const open = receipt.querySelector("a")!;
    expect(open).toHaveAttribute("href", "https://dofe.gov.np/page-2");
    expect(open).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("uses Nepali numerals for citations and dates on the Nepali page", async () => {
    respond(200, answered);
    renderView("ne");
    await screen.findByText(/Apply at the passport office\./);
    expect(document.getElementById("source-1")).toHaveTextContent("२०२६-०३-०१");
    expect(screen.getAllByRole("link", { name: "स्रोत १" }).length).toBeGreaterThan(0);
  });

  it("offers a report link that remembers the question, on answers and on errors", async () => {
    respond(200, answered);
    const first = renderView();
    await screen.findByText(/Apply at the passport office\./);
    const href = new URL(screen.getByRole("link", { name: dictionary.en.report.link }).getAttribute("href")!, "http://x");
    expect(href.pathname).toBe("/en/report");
    expect(href.searchParams.get("about")).toBe("how do I get a passport");
    expect(href.searchParams.get("from")).toBe("/en/ask?q=how%20do%20I%20get%20a%20passport");
    first.unmount();
    respond(500, { detail: "x" });
    renderView();
    await screen.findByRole("heading", { name: t.errorH });
    expect(screen.getByRole("link", { name: dictionary.en.report.link })).toBeInTheDocument();
  });

  it("shows the server's fixed message and help links when it abstains, and no claims", async () => {
    respond(200, { ...answered, status: "abstained", claims: [], sources: [], reason: "We cannot answer this.", help_links: [source(3)] });
    renderView();
    expect(await screen.findByRole("heading", { name: t.abstainH })).toBeInTheDocument();
    expect(screen.getByText("We cannot answer this.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Page title 3/ })).toHaveAttribute("href", "https://dofe.gov.np/page-3");
    expect(screen.queryByRole("heading", { name: t.answerH })).not.toBeInTheDocument();
  });

  it("shows the retry delay on a 429 and retries by asking again", async () => {
    respond(429, { detail: "x", retry_after_seconds: 45, help_links: [] });
    renderView();
    expect(await screen.findByText("Please try again in about 45 seconds.")).toBeInTheDocument();
    respond(200, answered);
    await userEvent.click(screen.getByRole("button", { name: t.retry }));
    expect(await screen.findByText(/Apply at the passport office\./)).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("writes the retry delay in Nepali numerals on the Nepali page", async () => {
    respond(429, { detail: "x", retry_after_seconds: 60, help_links: [] });
    renderView("ne");
    expect(await screen.findByText(/६० सेकेन्ड/)).toBeInTheDocument();
  });

  it.each([
    [503, t.unavailableH],
    [500, t.errorH],
  ])("shows a calm message with a retry button for HTTP %i", async (status, heading) => {
    respond(status, { detail: "no" });
    renderView();
    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: t.retry })).toBeInTheDocument();
  });

  it("shows the offline message when the request never arrives", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderView();
    expect(await screen.findByRole("heading", { name: t.offlineH })).toBeInTheDocument();
  });

  it("never shows the server's raw detail text for an error", async () => {
    respond(500, { detail: "Traceback: secret" });
    renderView();
    await screen.findByRole("heading", { name: t.errorH });
    expect(document.body).not.toHaveTextContent("secret");
  });

  it("asks nothing and invites a question when there is no ?q=", () => {
    query = "";
    vi.stubGlobal("fetch", vi.fn());
    renderView();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(t.noQuestionH);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("sends a new question to the same page in the URL, trimmed and encoded", async () => {
    respond(200, answered);
    renderView();
    await screen.findByText(/Apply at the passport office\./);
    await userEvent.type(screen.getByLabelText(t.questionLabel), "  fee & time?  {Enter}");
    expect(push).toHaveBeenCalledWith("/en/ask?q=fee%20%26%20time%3F");
  });

  it("ignores an empty new question", async () => {
    respond(200, answered);
    renderView();
    await screen.findByText(/Apply at the passport office\./);
    await userEvent.type(screen.getByLabelText(t.questionLabel), "   {Enter}");
    expect(push).not.toHaveBeenCalled();
  });

  it("does not show an old answer under a new question", async () => {
    respond(200, answered);
    const view = renderView();
    await screen.findByText(/Apply at the passport office\./);
    query = "another question";
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    view.rerender(<AskView lang="en" t={t} reportLabel="Report" />);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(t.loading));
    expect(screen.queryByText(/Apply at the passport office\./)).not.toBeInTheDocument();
  });
});
