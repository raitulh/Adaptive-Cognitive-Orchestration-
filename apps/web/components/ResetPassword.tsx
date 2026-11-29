"use client";
import { Suspense } from "react";
import { ResetPasswordForm } from "@/components/RecoveryForms";
export default function ResetPassword(){return <Suspense fallback={<main className="auth-form-side">Loading…</main>}><ResetPasswordForm/></Suspense>}
