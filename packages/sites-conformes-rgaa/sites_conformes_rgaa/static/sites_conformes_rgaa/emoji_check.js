// Evaluates the "check-emoji-hidden" check of Wagtail's content checker
// (declared in wagtail_hooks.py): an element passes unless its own text holds
// an emoji that screen readers would read out.
(() => {
  // Characters shown as emoji: by default, when followed by the emoji
  // variation selector, or as a flag.
  const EMOJI = /\p{Emoji_Presentation}|\p{Extended_Pictographic}️|\p{Regional_Indicator}/u;

  window.wagtail.userbar.registerCheck(
    'check-emoji-hidden',
    (node) =>
      node.closest('[aria-hidden="true"]') !== null ||
      ![...node.childNodes].some(
        (child) => child.nodeType === Node.TEXT_NODE && EMOJI.test(child.data),
      ),
  );
})();
