import { hierarchy, treemap, treemapSquarify } from "d3-hierarchy";
import { useEffect, useMemo, useRef, useState } from "react";
import { HeatCell } from "@/components/ui/heat-cell";
import { cn } from "@/lib/utils";

export interface TreemapItem {
  id: string;
  label: string;
  /** Area weight (must be above 0 to be drawn). */
  size: number;
  /** Change in percent points: sets the colour. */
  value: number | null;
}

interface Props {
  items: TreemapItem[];
  scale?: number;
  onSelect?: (id: string) => void;
  className?: string;
}

/** Box width in px, followed live (800 where the browser can't measure, e.g. tests). */
function useWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [w, setW] = useState(800);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const read = () => el.clientWidth > 0 && setW(el.clientWidth);
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

/** Squarified treemap (d3-hierarchy layout) drawn as positioned HeatCells. Labels hide on small cells. */
export function Treemap({ items, scale = 5, onSelect, className }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const height = Math.round(width * 0.625);
  const leaves = useMemo(() => {
    const kept = items.filter((i) => i.size > 0);
    if (kept.length === 0) return [];
    const root = hierarchy<{ children?: TreemapItem[] } & Partial<TreemapItem>>({ children: kept })
      .sum((d) => d.size ?? 0)
      .sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
    const laid = treemap<typeof root.data>().tile(treemapSquarify).size([width, height]).paddingInner(2)(root);
    return laid.leaves().map((l) => ({ item: l.data as TreemapItem, x: l.x0, y: l.y0, w: l.x1 - l.x0, h: l.y1 - l.y0 }));
  }, [items, width, height]);
  return (
    <div ref={box} className={cn("relative w-full", className)} style={{ height }} data-testid="treemap">
      {leaves.map(({ item, x, y, w, h }) => (
        <HeatCell
          key={item.id}
          value={item.value}
          label={item.label}
          scale={scale}
          onClick={onSelect ? () => onSelect(item.id) : undefined}
          className="absolute"
          style={{ left: x, top: y, width: w, height: h }}
        >
          {w >= 64 && h >= 44 ? <span className="max-w-full truncate text-xs">{item.label}</span> : null}
        </HeatCell>
      ))}
    </div>
  );
}
