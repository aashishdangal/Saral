import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { REPORT_REASONS } from "@/api/report";
import { dictionary, LANGS } from "@/i18n/dictionary";
import { ReportForm } from "./ReportForm";
import { ReportLink } from "./ReportLink";

const t = dictionary.en.report;

function respond(status: number, body: unknown = {}) {
  const f = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", f);
  return f;
}
const renderForm = (props: Partial<{ about: string; from: string; lang: "en" | "ne" }> = {}) =>
  render(<ReportForm lang={props.lang ?? "en"} t={dictionary[props.lang ?? "en"].report} about={props.about ?? ""} from={props.from ?? ""} />);

afterEach(() => vi.unstubAllGlobals());

describe("ReportForm", () => {
  it("has a label for every reason the API accepts, in both languages", () => {
    for (const lang of LANGS) {
      expect(Object.keys(dictionary[lang].report.reasons).sort()).toEqual([...REPORT_REASONS].sort());
    }
  });

  it("shows what is being reported only when it is known", () => {
    const { unmount } = renderForm({ about: "How do I get a passport?" });
    expect(screen.getByText("How do I get a passport?")).toBeInTheDocument();
    unmount();
    renderForm();
    expect(screen.queryByText(t.aboutH)).not.toBeInTheDocument();
  });

  it("refuses to send without a reason, says so, and focuses the first reason", async () => {
    const f = respond(201);
    renderForm();
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    expect(screen.getByText(t.reasonRequired)).toBeInTheDocument();
    expect(f).not.toHaveBeenCalled();
    expect(screen.getByRole("radio", { name: t.reasons.wrong_fee })).toHaveFocus();
  });

  it("requires details when the reason is 'other'", async () => {
    const f = respond(201);
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.other }));
    await userEvent.type(screen.getByLabelText(t.detailL), "   ");
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    expect(screen.getByText(t.detailRequired)).toBeInTheDocument();
    expect(f).not.toHaveBeenCalled();
    expect(screen.getByLabelText(t.detailL)).toHaveFocus();
  });

  it("sends reason, trimmed details, trimmed email, page and language, then thanks the visitor", async () => {
    const f = respond(201);
    renderForm({ from: "/en/ask?q=x" });
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.wrong_fee }));
    await userEvent.type(screen.getByLabelText(t.detailL), "  It is Rs. 5000 now  ");
    await userEvent.type(screen.getByLabelText(t.contactL), " a@b.co ");
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    expect(await screen.findByRole("heading", { name: t.sentH })).toBeInTheDocument();
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({
      reason: "wrong_fee",
      details: "It is Rs. 5000 now",
      email: "a@b.co",
      page: "/en/ask?q=x",
      lang: "en",
    });
    expect(screen.getByRole("link", { name: t.back })).toHaveAttribute("href", "/en/ask?q=x");
  });

  it("leaves the email out when none is given, and links home when there is no page to go back to", async () => {
    const f = respond(201);
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.outdated }));
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    await screen.findByRole("heading", { name: t.sentH });
    expect(JSON.parse(f.mock.calls[0][1].body)).not.toHaveProperty("email");
    expect(screen.getByRole("link", { name: t.home })).toHaveAttribute("href", "/en");
  });

  it("starts a fresh form on 'Another report'", async () => {
    respond(201);
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.outdated }));
    await userEvent.type(screen.getByLabelText(t.detailL), "x");
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    await userEvent.click(await screen.findByRole("button", { name: t.again }));
    expect(screen.getByLabelText(t.detailL)).toHaveValue("");
    expect(screen.getByRole("radio", { name: t.reasons.outdated })).not.toBeChecked();
  });

  it("disables the button while sending so a double click sends once", async () => {
    let finish: (r: Response) => void = () => {};
    const f = vi.fn(() => new Promise<Response>((res) => (finish = res)));
    vi.stubGlobal("fetch", f);
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.outdated }));
    const button = screen.getByRole("button", { name: t.submit });
    await userEvent.dblClick(button);
    expect(screen.getByRole("button", { name: t.sending })).toBeDisabled();
    expect(f).toHaveBeenCalledTimes(1);
    finish(new Response("{}", { status: 201 }));
    await screen.findByRole("heading", { name: t.sentH });
  });

  it.each([
    [503, t.unavailableText],
    [500, t.errorText],
  ])("keeps what was typed and shows a message when the API answers %i", async (status, message) => {
    respond(status);
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: t.reasons.outdated }));
    await userEvent.type(screen.getByLabelText(t.detailL), "keep me");
    await userEvent.click(screen.getByRole("button", { name: t.submit }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByLabelText(t.detailL)).toHaveValue("keep me");
    expect(screen.getByRole("button", { name: t.submit })).toBeEnabled();
  });

  it("writes the retry delay in Nepali numerals on the Nepali page", async () => {
    respond(429, { retry_after_seconds: 30 });
    renderForm({ lang: "ne" });
    await userEvent.click(screen.getByRole("radio", { name: dictionary.ne.report.reasons.outdated }));
    await userEvent.click(screen.getByRole("button", { name: dictionary.ne.report.submit }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("३० सेकेन्ड"));
  });
});

describe("ReportLink", () => {
  it("carries what is reported and where from, encoded", () => {
    render(<ReportLink lang="ne" label="Report" about="fee & time?" from="/ne/ask?q=a%20b" />);
    const href = screen.getByRole("link", { name: "Report" }).getAttribute("href")!;
    const url = new URL(href, "http://x");
    expect(url.pathname).toBe("/ne/report");
    expect(url.searchParams.get("about")).toBe("fee & time?");
    expect(url.searchParams.get("from")).toBe("/ne/ask?q=a%20b");
  });
  it("is a plain link when nothing is carried", () => {
    render(<ReportLink lang="en" label="Report" />);
    expect(screen.getByRole("link", { name: "Report" })).toHaveAttribute("href", "/en/report");
  });
});
