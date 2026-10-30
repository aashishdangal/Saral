# 017o – List ordinals and honest abstentions

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We fixed a case where the site said "we don't have an answer" even though it had found the right pages. Rule 7a in `rag/answer.py` (`span_has_unasserted_numbers`) now ignores **list ordinals** such as "१." and "२." in a source span. We also added two fixed abstention texts, so the site no longer claims "the sources do not answer" when the real problem was that we could not check the answer. Suite: 2249 passed (plus the known flaky cache test). Review: CHANGES NEEDED twice, then APPROVE.

## Why we did it
The developer asked the local site "how do i get passport?" and got "we don't have an answer". The sources were found: the Passport Department process page (nepalpassport.gov.np/process/-12). Its steps are inline numbered lists: "राहदानी आवेदन दर्ता गर्न १. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने …". A span copied from that text carries "१." and "२.". The claim does not restate them, so rule 7a ("the span carries no number the claim doesn't assert", from [016a-2](016a2-answer-contract.md)) rejected the whole answer. A correct answer looked like no answer, and the message was false.

## New concepts
- **List ordinal:** a number that only labels a list item ("१. फाराम रुजू गर्ने" means "step one: submit the form"). It is not a fact about the world.
- **Shape-based vs role-based rule:** a shape rule says "anything that looks like `7.` is an ordinal". A role rule says "it is an ordinal only if it plays the role of a list label". Shapes are shared by different things: "सात (७) दिनभित्र" ("within seven days") and "अवधि ७. दिन" look just like list labels but are real quantities.
- **Fail open vs fail closed:** failing open lets something through when unsure; failing closed blocks it. For numbers a user will act on, we must err toward enforcing (closed).
- **Honest abstention:** when we refuse, the text must say the true reason. See [018b](018b-ask-endpoint.md): we never show the model's own reason, only fixed texts.

## How it works
In `rag/answer.py`, `span_has_unasserted_numbers` skips a number only if all three hold:
1. It has the ordinal shape: a 1 to 2 digit number followed by "." or ")" (or written "(n)"), then a letter.
2. The next word is **not a unit**. Units are matched by **stem**: दिन…, हप्ता…, महिना…, वर्ष…, घण्टा…, रु…, anything containing दिन, Latin day/month/year/rs/npr/usd, and romanized din/mahina. So "७. दिनसम्म", "हप्तामा" and "कार्यदिन" are still caught.
3. It opens the span, or is part of an ascending run (1, 2, 3, each +1 from the last).

A missing unit errs toward **enforcing** the number. Rules 4, 5, 7b, 7c, 7d are unchanged. A fee row "१. नयाँ ३४ रु. १२,०००/-" still enforces 34 and 12,000, because only the leading "१." is exempted.

Second change: the answer path now has two fixed abstention texts, in English and Nepali (Romanized questions get Nepali).
- **Unverified:** the model tried an answer but it failed grounding. "We found official pages that may cover this, but could not check an answer against them automatically. Please read the pages below, or contact the office."
- **Not covered:** the existing text for a clean abstention.

The retrieved pages were already returned as `help_links` and shown, so the user can read them.

## Alternatives we didn't choose
- **Shape-only exemption (our first version).** Review broke it with real quantities: "सात (७) दिनभित्र", "शुल्क ५) रुपैयाँ", "15. Days" all lost their number from 7a. That would let a wrong deadline or fee through.
- **Exact unit list.** A second review found suffix variants ("७. दिनसम्म") failing open. Stem matching fixed that.
- **Drop rule 7a.** It protects against copying a span with a fee or deadline the claim silently omits. Too valuable.
- **Show the model's reason.** Rejected in 018b: it may be wrong or unsafe.

## Measured result
Offline over 369 committed claims: 0 changes (eval questions never hit inline step lists). After the change the developer's phrasing still abstains, but now **cleanly**: the model says the sources cover ordinary, official, fast-track and online routes but give no single complete summary (prompt rule 3, "no partial answers", is too strict for a multi-route "how do I" question). "How do I get a passport?" gives a factually right answer (two working days; fast service extra Rs 7,000 for 34 pages, Rs 10,000 for 66, checked against the page). It mixes Nepali fragments into English ("रु. थप ७,०००।-") because answer_v2's rule 5 says to copy numbers exactly. One claim also dropped "दुई" (two), which the source writes as a word. These are prompt issues for v3, not validator issues. Also: without "a", the Official/Service/Diplomatic passport page ranked first.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_answer.py -k "ordinal or abstain"
```
If `-k` selects nothing on your copy, run `python -m pytest -q tests/test_answer.py tests/test_api.py` instead.

## Problems we hit
The two review rounds above. Teaching point: define an exemption by what a token **is**, not what it **looks like**, and test it against real values that share the shape.

## What's next
Prompt v3: allow a multi-route summary, keep the answer in one language, and handle numbers written as words. Nice-to-have: the frontend heading still says "We don't have an answer to this" for both kinds of abstention.

## Check your understanding
1. Why did a correct passport answer turn into "we don't have an answer"?
2. Why is "सात (७) दिनभित्र" not treated as a list ordinal?
3. Why does a missing unit in the list make the rule stricter instead of looser?

<details>
<summary>Answers</summary>

1. The copied span contained list labels "१." and "२." that the claim did not restate, so rule 7a rejected it (fail closed), and the site then wrongly said the sources don't answer.
2. The next word is a unit (दिन, "days"), so the number is a real quantity: a deadline. Exempting it would let a wrong deadline through.
3. An unlisted unit means the number is not exempted, so it stays enforced. Unknown cases fail closed.
</details>
