"use client";

import { useEffect } from "react";
import { X, ArrowRight } from "lucide-react";

export default function RegistrationModal({ isOpen, onClose }) {
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === "Escape") onClose();
    };
    if (isOpen) {
      document.body.style.overflow = "hidden";
      window.addEventListener("keydown", handleKeyDown);
    } else {
      document.body.style.overflow = "";
    }
    return () => {
      document.body.style.overflow = "";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/90 backdrop-blur-md transition-opacity duration-300"
        onClick={onClose}
      />

      {/* Modal Dialog */}
      <div className="relative w-full max-w-lg overflow-hidden rounded-2xl border border-white/15 bg-black/95 p-6 sm:p-8 shadow-2xl backdrop-blur-xl transition-all duration-300">
        {/* Subtle white glow accent */}
        <div className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-white/5 blur-3xl" />
        <div className="pointer-events-none absolute -left-16 -bottom-16 h-48 w-48 rounded-full bg-white/5 blur-3xl" />

        {/* Close Button */}
        <button
          onClick={onClose}
          className="absolute right-5 top-5 flex h-9 w-9 items-center justify-center rounded-full border border-white/10 bg-white/5 text-slate-400 transition hover:border-white/30 hover:bg-white/10 hover:text-white cursor-pointer"
          aria-label="Close Modal"
        >
          <X className="h-5 w-5" />
        </button>

        {/* Content Header */}
        <div className="text-center my-4 space-y-4">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#0052FF]/10 border border-[#0052FF]/30 text-xs font-mono text-[#38bdf8] uppercase">
            Official Submission Workflow // Django Core
          </div>

          <h3 className="font-space text-2xl sm:text-3xl font-extrabold tracking-tight text-white uppercase">
            DIGINORTH HACKATHON 2026
          </h3>

          <p className="text-xs sm:text-sm text-slate-300 leading-relaxed font-light">
            Submit your team or solo project directly through the official Django Hackathon submission interface. All submissions are stored in the database and evaluated by Command Centre judges.
          </p>

          <div className="pt-4">
            <a
              href="/hackathon/submit/"
              className="button-enchanced is-primary w-full !py-3.5 text-center text-xs sm:text-sm font-bold uppercase tracking-wider cursor-pointer shadow-xl inline-flex items-center justify-center gap-2"
            >
              <span>LAUNCH HACKATHON APPLICATION</span>
              <ArrowRight className="h-4 w-4" />
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}
