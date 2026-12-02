import { cn } from "@/lib/utils";

/** Filled/capacity as a bar, with the minimum size marked. Display only. */
export function SeatBar({
  size,
  capacity,
  minSize,
  label,
}: {
  size: number;
  capacity: number;
  minSize: number;
  label: string;
}) {
  const pct = (n: number) => `${Math.min(100, (n / capacity) * 100)}%`;
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={capacity}
      aria-valuenow={size}
      className="relative h-2.5 w-full rounded-full bg-muted"
    >
      <div
        className={cn(
          "h-full rounded-full",
          size >= capacity ? "bg-destructive" : size < minSize ? "bg-amber-500" : "bg-primary",
        )}
        style={{ width: pct(size) }}
      />
      <div
        aria-hidden
        className="absolute top-[-2px] h-[14px] w-px bg-foreground/50"
        style={{ left: pct(minSize) }}
        title={`Minimum ${minSize}`}
      />
    </div>
  );
}
