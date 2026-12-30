/** Who the helpers are. `box` is their place in the hero picture: left, top, width and height in %. */
export const HELPERS = [
  {
    id: "record",
    name: "Record",
    says: "I save real runs while your agent still works.",
    box: [2.22, 9.49, 26.14, 63.45],
    eyes: 25.6, // How far down the eyes are, in % of the helper. They close towards this line.
  },
  {
    id: "replay",
    name: "Replay",
    says: "I give the changed agent the same answers again.",
    box: [25.99, 20.09, 20.26, 52.53],
    eyes: 50.9,
  },
  {
    id: "compare",
    name: "Compare",
    says: "I line up old and new runs, step by step.",
    box: [45.21, 13.45, 18.48, 63.29],
    eyes: 42.5,
  },
  {
    id: "blame",
    name: "Blame",
    says: "I test mixes of your edits until one is left.",
    box: [65.71, 7.59, 12.7, 66.93],
    eyes: 19.3,
  },
  {
    id: "decide",
    name: "Decide",
    says: "I say Pass, Block or Unsure. I never guess.",
    box: [79.5, 1.42, 18.48, 73.42],
    eyes: null, // A camera lens, which doesn't blink.
  },
] as const;
