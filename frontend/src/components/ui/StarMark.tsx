type StarMarkProps = {
  size?: number;
  spin?: boolean;
  outline?: boolean;
  className?: string;
};

/** Étoile à huit branches (khatem) : repère de marque, état « en cours » et puce des sources. */
export function StarMark({ size = 20, spin = false, outline = false, className }: StarMarkProps) {
  const classes = ["sc-star", spin ? "sc-star-spin" : "", outline ? "sc-star-outline" : "", className ?? ""]
    .filter(Boolean)
    .join(" ");
  return (
    <svg
      className={classes}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="5" y="5" width="14" height="14" rx="1" />
      <rect x="5" y="5" width="14" height="14" rx="1" transform="rotate(45 12 12)" />
    </svg>
  );
}
