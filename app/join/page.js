"use client";

import { useState } from "react";
import Navbar from "@/components/Navbar";
import Footer from "@/components/Footer";
import { ArrowRight, Sparkles, Compass, BookOpen, Cpu, Users, Handshake, HeartHandshake, DollarSign } from "lucide-react";

export default function JoinPage() {
  const [activePathway, setActivePathway] = useState("community");

  const pathways = [
    {
      id: "community",
      code: "01 · Community",
      title: "Community Membership",
      desc: "Connect, attend Friday & Saturday activities, and collaborate with other builders.",
      icon: Compass,
    },
    {
      id: "academy",
      code: "02 · Academy",
      title: "Academy Application",
      desc: "Express interest in structured, practical emerging technology learning cohorts.",
      icon: BookOpen,
    },
    {
      id: "buildlab",
      code: "03 · BuildLab",
      title: "BuildLab Application",
      desc: "Join multidisciplinary project teams solving verified regional problems.",
      icon: Cpu,
    },
    {
      id: "mentor",
      code: "04 · Mentor",
      title: "Mentor Application",
      desc: "Support builders with relevant technical, product, research, or venture experience.",
      icon: Users,
    },
    {
      id: "partner",
      code: "05 · Partner",
      title: "Partnership Enquiry",
      desc: "Bring institutions, communities, users, real challenges, or pilot opportunities.",
      icon: Handshake,
    },
    {
      id: "sponsor",
      code: "06 · Support",
      title: "Sponsorship Enquiry",
      desc: "Support talent, open infrastructure, hardware labs, and credible tech initiatives.",
      icon: HeartHandshake,
    },
    {
      id: "invest",
      code: "07 · Investment",
      title: "Investment Enquiry",
      desc: "Connect with emerging projects, vetted teams, and high-growth Northern startups.",
      icon: DollarSign,
    },
  ];

  return (
    <main className="min-h-screen bg-black text-white selection:bg-white selection:text-black font-space">
      <Navbar />

      {/* Hero Section */}
      <section className="pt-36 pb-20 px-6 max-w-7xl mx-auto">
        <div className="text-center max-w-3xl mx-auto mb-16">
          <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-white/5 border border-white/10 text-[#38bdf8] text-xs font-mono font-semibold uppercase tracking-widest mb-6">
            <Sparkles className="w-4 h-4 text-[#38bdf8]" />
            Official DigiNorth Intake
          </div>
          <h1 className="text-4xl sm:text-6xl font-black tracking-tight mb-6 uppercase">
            JOIN THE <span className="text-transparent bg-clip-text bg-gradient-to-r from-white via-[#93c5fd] to-[#0052FF] drop-shadow-[0_0_35px_rgba(0,82,255,0.45)]">DIGINORTH ECOSYSTEM</span>
          </h1>
          <p className="text-slate-300 text-base sm:text-xl font-light leading-relaxed">
            Select your engagement pathway and access the official registration workflow.
          </p>
        </div>

        {/* Pathways & Action Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Pathway Selection list */}
          <div className="lg:col-span-5 space-y-3">
            <h2 className="text-xs font-mono text-slate-400 uppercase tracking-widest font-semibold mb-4">
              1. Select Engagement Pathway
            </h2>
            <div className="space-y-2.5">
              {pathways.map((p) => {
                const Icon = p.icon;
                const isSelected = activePathway === p.id;
                return (
                  <button
                    key={p.id}
                    onClick={() => setActivePathway(p.id)}
                    className={`w-full p-4 rounded-2xl text-left transition-all duration-200 flex items-start gap-4 cursor-pointer border ${
                      isSelected
                        ? "bg-black border-[#0052FF] shadow-[0_0_25px_rgba(0,82,255,0.25)]"
                        : "bg-black/60 border-white/10 hover:border-white/20"
                    }`}
                  >
                    <div className={`p-2.5 rounded-xl border shrink-0 ${isSelected ? "bg-[#0052FF] text-white border-[#0052FF]" : "bg-white/5 border-white/10 text-slate-400"}`}>
                      <Icon className="w-4 h-4" />
                    </div>
                    <div>
                      <span className={`text-[0.68rem] font-mono font-bold uppercase tracking-wider block mb-0.5 ${isSelected ? "text-[#38bdf8]" : "text-slate-400"}`}>
                        {p.code}
                      </span>
                      <h3 className="text-sm font-bold text-white uppercase">{p.title}</h3>
                      <p className="text-xs text-slate-400 leading-relaxed font-light mt-1">{p.desc}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Direct Presentation & Registration Launcher Card */}
          <div className="lg:col-span-7 bg-black border border-white/15 rounded-3xl p-8 sm:p-12 shadow-2xl">
            <div className="text-center pb-6 border-b border-white/10 mb-8">
              <span className="text-xs font-mono text-slate-400 uppercase tracking-wider font-semibold">
                Active Pathway: <span className="text-[#38bdf8] uppercase font-bold">{activePathway}</span>
              </span>
            </div>

            <div className="text-center space-y-6">
              <div className="inline-flex h-16 w-16 items-center justify-center rounded-full bg-[#0052FF]/10 border border-[#0052FF]/30 text-[#38bdf8]">
                <Compass className="h-8 w-8" />
              </div>

              <div>
                <h3 className="text-2xl sm:text-3xl font-extrabold text-white uppercase tracking-tight">
                  Official Community Registration
                </h3>
                <p className="mt-3 text-slate-300 text-sm sm:text-base font-light leading-relaxed max-w-lg mx-auto">
                  Submit your details directly to the Django DigiNorth engine. Your registration will validate against official models and persist into the Admin Command Centre.
                </p>
              </div>

              <div className="p-6 rounded-2xl bg-white/5 border border-white/10 text-left space-y-2">
                <span className="text-xs font-mono text-[#38bdf8] uppercase block font-semibold">Single Source of Truth // Django Core</span>
                <p className="text-xs text-slate-400 font-light leading-relaxed">
                  Collects Basic Information, Technical Background, Interests & Goals, Community Contributions, and Community Expectations according to the Django <code className="text-white">CommunityRegistration</code> model.
                </p>
              </div>

              <div className="pt-4">
                <a
                  href="/community/register/"
                  className="button-enchanced is-primary w-full !py-4 text-center text-sm font-bold uppercase tracking-wider cursor-pointer shadow-2xl inline-flex items-center justify-center gap-2"
                >
                  <span>LAUNCH OFFICIAL COMMUNITY FORM</span>
                  <ArrowRight className="h-4 w-4" />
                </a>
              </div>
            </div>
          </div>
        </div>
      </section>

      <Footer />
    </main>
  );
}
