export function PracticeBrand({ name }: { name: string }) {
  return <div className="flex items-center gap-3 text-[#244a3c]">
    <span aria-hidden="true" className="grid h-10 w-10 shrink-0 place-items-center rounded-[50%_50%_50%_12px] bg-[#244a3c] font-serif text-xl font-semibold text-[#f7f0dd]">
      {name.slice(0, 1).toUpperCase()}
    </span>
    <strong className="font-serif text-xl font-semibold">{name}</strong>
  </div>;
}
