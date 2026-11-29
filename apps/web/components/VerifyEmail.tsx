"use client";
import { useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
export default function VerifyEmail(){
  const params=useSearchParams(); const router=useRouter(); const [message,setMessage]=useState("Verifying your email…"); const [error,setError]=useState(false);
  useEffect(()=>{const token=params.get("token"); if(!token){setMessage("Verification token is missing.");setError(true);return;} api("/api/v1/auth/verify-email",{method:"POST",body:JSON.stringify({token})}).then(()=>{setMessage("Your email has been verified. Redirecting to your workspace…");setTimeout(()=>router.push("/dashboard"),900);}).catch(e=>{setMessage(e instanceof Error?e.message:"Verification failed");setError(true);});},[params,router]);
  return <main className="auth-form-side" style={{minHeight:"100vh"}}><div className="card" style={{padding:32,maxWidth:440}}><div className="brand"><span className="brand-mark">A</span>ACO</div><h1 className="serif" style={{fontSize:34,fontWeight:400}}>Email verification</h1><p className={error?"error":"success"}>{message}</p><Link href="/sign-in" className="btn btn-primary">Return to sign in</Link></div></main>;
}
