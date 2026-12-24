import { useEffect, useRef } from 'react';
import { runCells } from './scene';

/** The cell scene. `where(seconds)` returns the step from 0 (storm) to 4 (dashboard chart). */
export default function Cells({ where, onFrame, className = '' }) {
  const box = useRef(null);
  const now = useRef({});
  useEffect(() => { now.current = { where, onFrame }; });
  useEffect(() => {
    // A new canvas each time: a released 3D context can't be used again.
    const canvas = document.createElement('canvas');
    canvas.className = 'block size-full';
    box.current.append(canvas);
    const stop = runCells(canvas, (t) => now.current.where(t), (f) => now.current.onFrame?.(f));
    return () => { stop(); canvas.remove(); };
  }, []);
  return <div ref={box} aria-hidden="true" className={`bg-marker ${className}`} />;
}
