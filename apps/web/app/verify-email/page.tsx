import { Suspense } from "react";
import VerifyEmail from "@/components/VerifyEmail";
export default function VerifyPage(){return <Suspense fallback={<main className="auth-form-side">Loading verification…</main>}><VerifyEmail/></Suspense>}
