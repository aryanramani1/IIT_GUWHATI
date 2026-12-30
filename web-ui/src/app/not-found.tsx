import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col items-center justify-center px-6 text-center">
      <div className="rounded-2xl border border-slate-400/15 bg-[#101726]/90 p-8 shadow-2xl">
        <div className="font-mono text-[11px] font-bold uppercase tracking-widest text-cyan-400">
          HTTP 404
        </div>
        <h1 className="mt-2 text-[22px] font-bold tracking-tight text-white">
          Page Not Found
        </h1>
        <p className="mt-2 text-[13px] text-slate-400">
          Return to the Spend It Right Quant Influencer Decision Engine dashboard.
        </p>
        <Link
          href="/"
          className="mt-5 inline-flex rounded-xl bg-cyan-400 px-4 py-2 text-[12.5px] font-semibold text-[#04141b] hover:bg-cyan-300"
        >
          Back to Engine
        </Link>
      </div>
    </main>
  );
}
