// Íconos de trazo (como Kanu): el color y el grosor vienen del CSS, clase «ic».
const I = ({ d, children }: { d?: string; children?: React.ReactNode }) => (
  <svg className="ic" viewBox="0 0 24 24">{d ? <path d={d} /> : children}</svg>
);

export const IcEdit = () => (
  <I><path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1" /><circle cx="15" cy="6" r="2" /><circle cx="9" cy="12" r="2" /><circle cx="17" cy="18" r="2" /></I>
);
export const IcCrop = () => <I d="M6 2v14a2 2 0 0 0 2 2h14M18 22V8a2 2 0 0 0-2-2H2" />;
export const IcHistory = () => (
  <I><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v4h4" /><path d="M12 8v4l3 2" /></I>
);
export const IcEye = () => (
  <I><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z" /><circle cx="12" cy="12" r="2.8" /></I>
);
export const IcEyeOff = () => (
  <I><path d="M2 12s3.6-6.5 10-6.5c2 0 3.7.6 5.1 1.5M22 12s-3.6 6.5-10 6.5c-2 0-3.7-.6-5.1-1.5" /><path d="M4 20 20 4" /></I>
);
export const IcChevron = () => <I d="m6 9 6 6 6-6" />;
export const IcUndo = () => (<I><path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" /></I>);
export const IcRedo = () => (<I><path d="m15 14 5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" /></I>);
export const IcUpload = () => (<I><path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></I>);
export const IcGear = () => (
  <I><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></I>
);
export const IcReset = () => (<I><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v4h4" /></I>);
export const IcCopy = () => (<I><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></I>);
export const IcSparkle = () => <I d="M12 3v4M12 17v4M3 12h4M17 12h4M6.3 6.3l2.5 2.5M15.2 15.2l2.5 2.5M6.3 17.7l2.5-2.5M15.2 8.8l2.5-2.5" />;
export const IcExport = () => (<I><path d="M12 4v11M7 10l5 5 5-5" /><path d="M4 18v1a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-1" /></I>);

// Recortar y girar
export const IcAutoStraight = () => (
  <I><path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4" /><path d="M7 14.5 17 9.5" /><path d="M12 2.5v1.5M12 20v1.5" /></I>
);
export const IcResetArc = () => (<I><path d="M4 14a8 8 0 0 1 15.5-3" /><path d="M4 9v5h5" /><path d="M4 19h16" /></I>);
export const IcOrient = () => (<I><rect x="4" y="9" width="10" height="11" rx="1" /><path d="M10 4h4a4 4 0 0 1 4 4v3" /><path d="m15.5 8.5 2.5 2.5 2.5-2.5" /></I>);
export const IcLock = () => (<I><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></I>);
export const IcUnlock = () => (<I><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 7.7-1.5" /></I>);
export const IcRotR = () => (<I><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3" strokeDasharray="1.6 2.4" /><path d="M18 3v4h-4" /></I>);
export const IcRotL = () => (<I><path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3" strokeDasharray="1.6 2.4" /><path d="M6 3v4h4" /></I>);
export const IcFlipH = () => (<I><path d="M12 3v18" strokeDasharray="2 2" /><path d="M9 7 4 12l5 5z" /><path d="M15 7l5 5-5 5z" /></I>);
export const IcFlipV = () => (<I><path d="M3 12h18" strokeDasharray="2 2" /><path d="M7 9l5-5 5 5z" /><path d="M7 15l5 5 5-5z" /></I>);
// pincel corrector: una curita, como el de Photoshop
export const IcHeal = () => (
  <I><path d="M4.6 14.2 14.2 4.6a3 3 0 0 1 4.2 0l1 1a3 3 0 0 1 0 4.2l-9.6 9.6a3 3 0 0 1-4.2 0l-1-1a3 3 0 0 1 0-4.2z" />
    <path d="M9.5 9.5l5 5" /><circle cx="11" cy="12" r=".4" /><circle cx="12" cy="11" r=".4" /><circle cx="13" cy="13" r=".4" /></I>
);
export const IcTrash = () => (<I><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></I>);
