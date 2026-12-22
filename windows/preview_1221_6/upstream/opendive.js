// OpenDive v1.11.2. Extracted pure functions. See OpenDive-LICENSE.txt.

// Workflows also accept these prefixes but their values are case-sensitive.
function withoutCommandPrefix(input) {
  return input
    .replace(/^(?:hey,?\s+)?zero,?\s+/i, "")
    .replace(/^(?:please,?\s+)?(?:can|could)\s+you\s+/i, "")
    .replace(/^please,?\s+/i, "");
}
// Scan a transcript once from the end, including when punctuation is followed
// by ordinary text. Values inside the request must stay intact.
function trimSentence(input, punctuation = ".!?") {
  const text = input.trim();
  let end = text.length;
  while (end && punctuation.includes(text[end - 1])) end--;
  return text.slice(0, end).replace(/\s+$/, "");
}
// A new desktop frame can drown out a correction to the previous answer.
// Recognize only explicit conversation cues. An ambiguous follow-up, a visual
// question or a request to act still goes through the normal desktop path.
const followUps = [
  /^(?:what|which (?:one|option|name)) did (?:i|you|we) (?:just |originally )?(?:say|ask|mean|mention|choose|pick|recommend|call|decide|discuss)\b/,
  /^what (?:was|were) (?:my|your|our) (?:last|previous|original|first) (?:answer|question|message|choice)\b/,
  /^(?:what were we (?:talking about|discussing)|do you remember what (?:i|we) (?:said|asked|discussed))\b/,
  /^(?:can you )?(?:repeat|rephrase|explain|summarize) (?:that answer|your (?:last |previous )?(?:answer|reply)|our conversation)\b/,
  /^(?:(?:no|actually|sorry)[, ]+)?(?:i (?:meant|was (?:asking|talking) about|had that backwards)|that(?:'s| is) not what i (?:meant|asked)|you misunderstood (?:me|my question))\b/,
  /^why (?:did you |do you (?:keep )?)(?:misunderstand|misread) (?:me|my question)\b/,
];
const visual =
  /\b(?:screen|screenshot|display|visible|selected|highlighted|window|tab|page|link|button|dialog|menu|field|panel|cursor|icon|sidebar|error|heading|document|image|on the (?:left|right))\b/;
const action =
  /\b(?:click|press|select|open|close|launch|switch|scroll|type|copy|paste|move|drag|search|show|point|read|send|save|delete|run|play|do it|do that|try again|go to|bring up|navigate|take me|fill in)\b/;

function conversation(text, history, preferences) {
  if (typeof text !== "string" || !history.length) return;
  const question = text
    .trim()
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/\s+/g, " ");
  if (
    visual.test(question) ||
    action.test(question) ||
    !followUps.some((pattern) => pattern.test(question))
  )
    return;
  return [
    {
      role: "system",
      content: [
        "Answer briefly from the conversation. Use the user's latest correction to resolve references, even if it contradicts an earlier answer. If the conversation does not say, ask for clarification. No current screen or desktop actions are available for this reply.",
        preferences,
      ]
        .filter(Boolean)
        .join("\n"),
    },
    ...history,
    { role: "user", content: text },
  ];
}
// Keep only completed text pairs in this adapter's session. Screen and
// microphone payloads and tool arguments stay in the current request.
function remember(client, text, answer, display = answer) {
  if (client.done(display, true) === false || client.closed) return;
  client.history = [
    ...client.history,
    { role: "user", content: text || "Previous spoken request" },
    { role: "assistant", content: answer },
  ].slice(-8);
}
const compact = { width: 472, height: 84 };

// Keep the bar's top center as its anchor. A panel that grows near a
// display edge may have to shift, but closing it should undo that shift.
// Dragging either size establishes a new anchor on the current display.
class BarBounds {
  fit(
    screen,
    current,
    height = current.height,
    settings = false,
    folded = false
  ) {
    const { bounds, workArea } = screen.getDisplayMatching(current);
    // Electron can return a display even when the bar's screen is gone.
    if (
      current.x + current.width <= bounds.x ||
      current.y + current.height <= bounds.y ||
      current.x >= bounds.x + bounds.width ||
      current.y >= bounds.y + bounds.height
    )
      return this.place(
        screen.getPrimaryDisplay().workArea,
        null,
        height,
        settings,
        folded
      );
    return this.place(workArea, current, height, settings, folded);
  }

  place(area, current, height, settings = false, folded = false) {
    const width = Math.min(
      area.width,
      settings === "workspace"
        ? 764
        : settings
          ? 544
          : folded
            ? 306
            : compact.width
    );
    height = Math.min(
      area.height,
      720,
      Math.max(folded && !settings ? 72 : compact.height, Math.ceil(height))
    );
    if (!current) {
      this.center = area.x + area.width / 2;
      this.top = area.y + 12;
    } else if (!this.last || current.x !== this.last.x || current.y !== this.last.y) {
      this.center = current.x + current.width / 2;
      this.top = current.y;
    }
    const x = Math.max(
      area.x,
      Math.min(
        Math.round(this.center - width / 2),
        area.x + area.width - width
      )
    );
    const y = Math.max(
      area.y,
      Math.min(this.top, area.y + area.height - height)
    );
    this.last = { x, y, width, height };
    return this.last;
  }
}
// Use the bar's current monitor, independently of the display being shared.
// Keep both the Stop control and approval buttons on screen when possible.
function reviewBounds(area, bar) {
  const width = Math.min(398, area.width);
  const height = Math.min(300, area.height);
  const right = area.x + area.width - width;
  const bottom = area.y + area.height - height;
  const center = bar ? bar.x + bar.width / 2 : area.x + area.width / 2;
  let x = Math.round(center - width / 2);
  let y = Math.round(area.y + (area.height - height) / 2);
  if (bar) {
    const below = bar.y + bar.height + 4;
    const above = bar.y - height - 4;
    if (below <= bottom) y = below;
    else if (above >= area.y) y = above;
    else if (bar.x + bar.width + 4 <= right) x = bar.x + bar.width + 4;
    else if (bar.x - width - 4 >= area.x) x = bar.x - width - 4;
    else y = below;
  }
  return {
    x: Math.max(area.x, Math.min(x, right)),
    y: Math.max(area.y, Math.min(y, bottom)),
    width,
    height,
  };
}
// Zero calls these with primitive data only. No Qt objects exposed.
function placeZero(x,y,width,height) {
  return new BarBounds().place({x,y,width,height},null,76,false,true)
}
function followUp(text) {
  return !!conversation(text, [{role:"assistant",content:""}])
}
