import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as Pointer } from "react";
import type { Spot } from "../playback";
import { paint, projection, type Camera } from "./paint";
import type { Picture } from "./picture";

export type Gesture = { spot: Spot; reach: number; start: boolean; end: boolean };

type Props = {
  picture: Picture;
  linkedCamera?: [Camera, React.Dispatch<React.SetStateAction<Camera>>];
  art: boolean;
  detailedMap?: boolean;
  searchStyle?: boolean;
  panning: boolean;
  cursor: string;
  /** Called through a press, with how far a fingertip reaches as a share of the map. */
  onGesture?: (g: Gesture) => void;
  /** A click that didn't drag the map. */
  onTap?: (spot: Spot, reach: number) => void;
};

const WHOLE: Camera = { zoom: 1, x: 0, y: 0 };
const REACH = 16;

function inBounds(camera: Camera, size: number): Camera {
  const spare = size - size * camera.zoom;
  return { ...camera, x: Math.min(0, Math.max(spare, camera.x)), y: Math.min(0, Math.max(spare, camera.y)) };
}

export function MapView({ picture, linkedCamera, art, detailedMap = false, searchStyle = false, panning, cursor, onGesture, onTap }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState(600);
  const local = useState(WHOLE);
  const [camera, setCamera] = linkedCamera ?? local;
  const [, setLoads] = useState(0);
  const press = useRef<"pan" | "tool" | null>(null);
  const dragged = useRef(0);
  const redraw = useCallback(() => setLoads((n) => n + 1), []);

  useLayoutEffect(() => {
    const watcher = new ResizeObserver(([entry]) => {
      setSize(Math.max(200, Math.floor(Math.min(entry.contentRect.width, entry.contentRect.height))));
      setCamera(WHOLE);
    });
    watcher.observe(box.current!);
    return () => watcher.disconnect();
  }, [setCamera]);

  useLayoutEffect(() => {
    const sharp = window.devicePixelRatio || 1;
    canvas.current!.width = size * sharp;
    canvas.current!.height = size * sharp;
  }, [size]);

  useLayoutEffect(() => {
    const c = canvas.current!.getContext("2d")!;
    const sharp = window.devicePixelRatio || 1;
    c.setTransform(sharp, 0, 0, sharp, 0, 0);
    paint(c, size, camera, picture, art, redraw, detailedMap, searchStyle);
  });

  // Text drawn before the font arrives would keep the wrong one until the next change.
  useEffect(() => void document.fonts.load('600 11px "Geist Variable"').then(redraw), [redraw]);

  useEffect(() => {
    // React's own wheel handler can't stop the page from scrolling.
    const target = canvas.current!;
    const zoom = (e: WheelEvent) => {
      e.preventDefault();
      setCamera((old) => {
        const next = Math.min(6, Math.max(1, old.zoom * Math.exp(-e.deltaY / 400)));
        const grow = next / old.zoom;
        return inBounds({ zoom: next, x: e.offsetX - (e.offsetX - old.x) * grow, y: e.offsetY - (e.offsetY - old.y) * grow }, size);
      });
    };
    target.addEventListener("wheel", zoom, { passive: false });
    return () => target.removeEventListener("wheel", zoom);
  }, [size, setCamera]);

  const gesture = (e: Pointer, start: boolean, end: boolean) => {
    const at = projection(size, camera);
    const edge = canvas.current!.getBoundingClientRect();
    onGesture?.({ spot: at.toMap(e.clientX - edge.left, e.clientY - edge.top), reach: REACH / at.scale, start, end });
  };

  return (
    <div className="map" ref={box}>
      <div className="map-frame" style={{ width: size, height: size }}><canvas
        ref={canvas}
        style={{ width: size, height: size, cursor: panning ? "grab" : cursor }}
        role="img"
        aria-label="Map"
        onPointerDown={(e) => {
          if (e.button > 1) return;
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          dragged.current = 0;
          press.current = panning || e.button === 1 || !onGesture ? "pan" : "tool";
          if (press.current === "tool") gesture(e, true, false);
        }}
        onPointerMove={(e) => {
          dragged.current += Math.abs(e.movementX) + Math.abs(e.movementY);
          if (press.current === "pan") setCamera((old) => inBounds({ ...old, x: old.x + e.movementX, y: old.y + e.movementY }, size));
          else if (press.current === "tool") gesture(e, false, false);
        }}
        onPointerUp={(e) => {
          if (press.current === "tool") gesture(e, false, true);
          else if (press.current === "pan" && dragged.current < 4 && e.button === 0) {
            const at = projection(size, camera);
            const edge = e.currentTarget.getBoundingClientRect();
            onTap?.(at.toMap(e.clientX - edge.left, e.clientY - edge.top), REACH / at.scale);
          }
          press.current = null;
        }}
        onPointerCancel={() => (press.current = null)}
      />
      </div>
    </div>
  );
}
