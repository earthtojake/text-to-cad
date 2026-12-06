export function OrthographicProjectionIcon({ className, strokeWidth = 1.45 }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
      <path
        d="M12 3.5 20 8v8l-8 4.5L4 16V8l8-4.5Z"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinejoin="round"
      />
      <path
        d="M4 8l8 4.5L20 8M12 12.5v8"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function PerspectiveProjectionIcon({ className, strokeWidth = 1.45 }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
      <path
        d="M12 4.6 19.6 6.1l-2 10.1-5.6 4.2-5.6-4.2-2-10.1L12 4.6Z"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinejoin="round"
      />
      <path
        d="M4.4 6.1 12 9.2l7.6-3.1M12 9.2v11.2"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

// Display's Navigation, at the same 1.45 stroke as the projections: the axis balls (three stems out of a centre, a ball
// at each end, in the faint shell they sit in) and the view cube (the cube, a face of it marked, as one is picked).
export function AxisBallsIcon({ className, strokeWidth = 1.45 }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9.5" stroke="currentColor" strokeWidth={strokeWidth} strokeOpacity="0.45" />
      <path d="M12 12V6.4M12 12l4.9 2.8M12 12l-4.9 2.8" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" />
      <circle cx="12" cy="5.6" r="2" fill="currentColor" />
      <circle cx="17.6" cy="15.2" r="2" fill="currentColor" />
      <circle cx="6.4" cy="15.2" r="2" fill="currentColor" />
    </svg>
  );
}

export function ViewCubeIcon({ className, strokeWidth = 1.45 }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
      <path d="M12 3.5 20 8v8l-8 4.5L4 16V8l8-4.5Z" stroke="currentColor" strokeWidth={strokeWidth} strokeLinejoin="round" />
      <path d="M4 8l8 4.5L20 8M12 12.5v8" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" />
      <path d="M12 12.5 20 8v8l-8 4.5Z" fill="currentColor" fillOpacity="0.35" />
    </svg>
  );
}
