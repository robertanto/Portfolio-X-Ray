/** Fingers can't point without touching, and phones have less room */
export const PHONE = matchMedia('(max-width: 760px)').matches
export const TOUCH = PHONE || matchMedia('(hover: none)').matches
