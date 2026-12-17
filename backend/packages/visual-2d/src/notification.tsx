import { enter, palette, type VisualContext } from "@apve/motion";

const appearance = {
  info: { accent: palette.blue, symbol: "i" },
  success: { accent: palette.accent, symbol: "✓" },
  warning: { accent: palette.warm, symbol: "!" },
} as const;

export type NotificationProps = {
  title: string;
  message: string;
  level?: keyof typeof appearance;
  context: VisualContext;
};

export function Notification({ title, message, level = "info", context }: NotificationProps) {
  const { accent, symbol } = appearance[level];
  const duration = Math.max(1, Math.round(context.fps * 0.4));
  const progress = enter(context.frame, duration);
  const scale = Math.min(context.width / 1080, context.height / 1920);
  const px = (value: number) => Math.round(value * scale);

  return (
    <aside
      aria-label={title}
      style={{
        margin: "0 7.2%",
        padding: `${px(25)}px ${px(29)}px`,
        display: "grid",
        gridTemplateColumns: `${px(59)}px minmax(0, 1fr)`,
        alignItems: "start",
        gap: px(19),
        background: palette.panel,
        border: `1px solid ${palette.border}`,
        borderLeft: `${Math.max(1, px(5))}px solid ${accent}`,
        borderRadius: px(19),
        color: palette.white,
        fontFamily: "Arial, Helvetica, sans-serif",
        opacity: progress,
        transform: `translateY(${px(18) * (1 - progress)}px)`,
      }}
    >
      <span
        aria-hidden="true"
        style={{
          boxSizing: "border-box",
          display: "grid",
          placeItems: "center",
          height: px(59),
          background: palette.ink,
          border: `1px solid ${accent}`,
          borderRadius: px(16),
          color: accent,
          fontSize: px(33),
          fontWeight: 700,
          lineHeight: 1,
        }}
      >
        {symbol}
      </span>
      <div style={{ minWidth: 0, overflowWrap: "anywhere" }}>
        <div style={{ fontSize: px(34), fontWeight: 700, lineHeight: 1.15 }}>{title}</div>
        <div style={{ color: palette.muted, fontSize: px(26), lineHeight: 1.37, marginTop: px(8) }}>
          {message}
        </div>
      </div>
    </aside>
  );
}
