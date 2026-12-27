const STATUS = {
  RUNNING: ["Running", "bg-sky-100 text-sky-900"],
  FILLED: ["Filled", "bg-emerald-100 text-emerald-900"],
  NEEDS_REVIEW: ["Needs review", "bg-amber-100 text-amber-900"],
  FAILED: ["Failed", "bg-red-100 text-red-900"],
};

export default function Badge({ status }) {
  const [text, color] = STATUS[status];
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-sm font-medium ${color}`}>{text}</span>;
}
