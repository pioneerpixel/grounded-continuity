/**
 * Class names shared by more than one component.
 *
 * Overpass leaves more room under the baseline than over the capitals, so text centered in a box
 * looks high. Boxes with a border or a fill take 0.1em more padding above than below.
 */

const TONES = {
  primary: 'border-navy bg-navy text-white hover:bg-navy-dark',
  secondary: 'border-control bg-white text-navy hover:bg-navy-pale',
} as const;

const SIZES = {
  large: 'gap-2 px-5 pb-[calc(0.75rem-0.1em)] pt-[calc(0.75rem+0.1em)] text-lg',
  medium: 'gap-2 px-4 pb-[calc(0.5rem-0.1em)] pt-[calc(0.5rem+0.1em)]',
  small: 'gap-1 px-3 pb-[calc(0.25rem-0.1em)] pt-[calc(0.25rem+0.1em)]',
} as const;

export function buttonClass(tone: keyof typeof TONES, size: keyof typeof SIZES): string {
  return `inline-flex items-center justify-center rounded border font-bold ${TONES[tone]} ${SIZES[size]}`;
}

export const INPUT =
  'mt-1 block w-full rounded border border-control bg-white px-3 pb-[calc(0.5rem-0.1em)] pt-[calc(0.5rem+0.1em)] font-normal aria-[invalid=true]:border-2 aria-[invalid=true]:border-urgent';

/** A closed-by-default section of the form, and the line that opens it. */
export const PANEL = 'rounded border border-line bg-white px-3 pb-[0.65rem] pt-[0.85rem]';
export const PANEL_TITLE = 'cursor-pointer text-lg font-bold';
