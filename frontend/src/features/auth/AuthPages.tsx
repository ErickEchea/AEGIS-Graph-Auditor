import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  ArrowLeft,
  CheckCircle2,
  Database,
  Lock,
  Network,
  Shield,
  Sparkles,
} from "lucide-react";
import { authApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";

const loginSchema = z.object({
  email: z.string().email("Ingresa un correo electrónico válido."),
  password: z.string().min(1, "Ingresa tu contraseña."),
});

const registerSchema = z.object({
  full_name: z.string().min(2, "Ingresa tu nombre completo."),
  organization_name: z.string().min(2, "Ingresa el nombre de tu organización."),
  email: z.string().email("Ingresa un correo electrónico válido."),
  password: z
    .string()
    .min(10, "Mínimo 10 caracteres.")
    .regex(/[A-Z]/, "Incluye al menos una mayúscula.")
    .regex(/[a-z]/, "Incluye al menos una minúscula.")
    .regex(/[0-9]/, "Incluye al menos un número.")
    .regex(/[^A-Za-z0-9]/, "Incluye al menos un símbolo especial."),
});

const resetRequestSchema = z.object({
  email: z.string().email("Ingresa un correo válido."),
});

const resetConfirmSchema = z.object({
  token: z.string().min(16, "Token de recuperación inválido."),
  new_password: z
    .string()
    .min(10, "Mínimo 10 caracteres.")
    .regex(/[A-Z]/, "Incluye al menos una mayúscula.")
    .regex(/[a-z]/, "Incluye al menos una minúscula.")
    .regex(/[0-9]/, "Incluye al menos un número.")
    .regex(/[^A-Za-z0-9]/, "Incluye al menos un símbolo especial."),
});

function AuthSplitShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
}) {
  return (
    <div className="grid min-h-screen grid-cols-1 bg-[var(--bg-app)] lg:grid-cols-12">
      {/* Left Enterprise Brand Panel */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-[#070d19] p-12 text-slate-100 lg:col-span-5 lg:flex">
        <div className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-indigo-600/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -left-16 h-80 w-80 rounded-full bg-cyan-500/15 blur-3xl" />

        <div className="relative flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-lg">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <p className="text-base font-bold tracking-tight text-white">AEGIS GRAPH AUDITOR</p>
            <p className="text-[11px] uppercase tracking-widest text-cyan-400">
              Enterprise Document Intelligence
            </p>
          </div>
        </div>

        <div className="relative space-y-6">
          <h1 className="text-3xl font-bold leading-tight tracking-tight text-white">
            Auditoría documental basada en evidencias y grafos de conocimiento.
          </h1>
          <p className="text-sm leading-relaxed text-slate-400">
            Conecta cláusulas, proveedores, proyectos, fechas y montos a través de decenas de
            contratos con trazabilidad exacta por página e inferencia 100% local.
          </p>

          <div className="space-y-3 pt-2">
            {[
              {
                icon: Network,
                title: "GraphRAG Híbrido (Vector + Léxico + Neo4j)",
                desc: "Fusión RRF y recorridos multi-salto parametrizados con aislamiento por workspace.",
              },
              {
                icon: Sparkles,
                title: "Cero alucinaciones toleradas",
                desc: "Verificador de citas en backend que valida cada referencia contra páginas reales.",
              },
              {
                icon: Database,
                title: "Privacidad local con Ollama",
                desc: "Sin dependencia de APIs comerciales externas; modelos configurables por workspace.",
              },
            ].map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="flex items-start gap-3 rounded-xl border border-slate-800/80 bg-slate-900/50 p-3.5"
                >
                  <Icon className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                  <div>
                    <p className="text-xs font-semibold text-slate-100">{feat.title}</p>
                    <p className="mt-0.5 text-xs text-slate-400">{feat.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <p className="relative text-xs text-slate-500">
          Seguridad Argon2id • Rotación de Refresh Tokens • Protección CSRF • Aislamiento Multi-Tenant
        </p>
      </div>

      {/* Right Auth Form Panel */}
      <div className="flex flex-col items-center justify-center px-6 py-12 lg:col-span-7">
        <div className="w-full max-w-md space-y-6">
          <div className="flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 text-white">
              <Shield className="h-4 w-4" />
            </div>
            <span className="text-sm font-bold tracking-tight">AEGIS GRAPH AUDITOR</span>
          </div>

          <div>
            <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
              {title}
            </h2>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>
          </div>

          <div className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-xs sm:p-7 dark:border-slate-800 dark:bg-slate-900">
            {children}
          </div>
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<z.infer<typeof loginSchema>>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setServerError(null);
    try {
      const res = await authApi.login(values);
      setSession({
        accessToken: res.access_token,
        csrfToken: res.csrf_token,
        user: res.user,
        defaultWorkspaceId: res.default_workspace_id,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setServerError((err as Error).message || "Credenciales inválidas.");
    }
  });

  return (
    <AuthSplitShell
      title="Iniciar sesión"
      subtitle="Accede a tu espacio de auditoría documental y grafos de conocimiento."
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {serverError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-950/40 dark:text-rose-300">
            {serverError}
          </div>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="login-email">Correo electrónico</Label>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            placeholder="auditor@organizacion.com"
            {...form.register("email")}
          />
          {form.formState.errors.email && (
            <p className="text-xs text-rose-600">{form.formState.errors.email.message}</p>
          )}
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <Label htmlFor="login-password">Contraseña</Label>
            <Link
              to="/forgot-password"
              className="text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400"
            >
              ¿Olvidaste tu contraseña?
            </Link>
          </div>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            placeholder="••••••••••••"
            {...form.register("password")}
          />
          {form.formState.errors.password && (
            <p className="text-xs text-rose-600">{form.formState.errors.password.message}</p>
          )}
        </div>

        <Button type="submit" className="w-full" loading={form.formState.isSubmitting}>
          <Lock className="h-4 w-4" />
          Entrar en AEGIS
        </Button>

        <p className="pt-2 text-center text-xs text-slate-500 dark:text-slate-400">
          ¿Aún no tienes una organización?{" "}
          <Link
            to="/register"
            className="font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
          >
            Crear cuenta empresarial
          </Link>
        </p>
      </form>
    </AuthSplitShell>
  );
}

export function RegisterPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<z.infer<typeof registerSchema>>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: "", organization_name: "", email: "", password: "" },
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setServerError(null);
    try {
      const res = await authApi.register(values);
      setSession({
        accessToken: res.access_token,
        csrfToken: res.csrf_token,
        user: res.user,
        defaultWorkspaceId: res.default_workspace_id,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setServerError((err as Error).message || "No se pudo completar el registro.");
    }
  });

  return (
    <AuthSplitShell
      title="Crear espacio empresarial"
      subtitle="Registra tu organización y comienza a indexar documentos en un grafo aislado."
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {serverError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-950/40 dark:text-rose-300">
            {serverError}
          </div>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="reg-name">Nombre completo</Label>
          <Input id="reg-name" placeholder="Elena Martínez" {...form.register("full_name")} />
          {form.formState.errors.full_name && (
            <p className="text-xs text-rose-600">{form.formState.errors.full_name.message}</p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="reg-org">Organización</Label>
          <Input
            id="reg-org"
            placeholder="Auditoría Corporativa S.A."
            {...form.register("organization_name")}
          />
          {form.formState.errors.organization_name && (
            <p className="text-xs text-rose-600">
              {form.formState.errors.organization_name.message}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="reg-email">Correo corporativo</Label>
          <Input
            id="reg-email"
            type="email"
            placeholder="elena@empresa.com"
            {...form.register("email")}
          />
          {form.formState.errors.email && (
            <p className="text-xs text-rose-600">{form.formState.errors.email.message}</p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="reg-password">Contraseña segura</Label>
          <Input
            id="reg-password"
            type="password"
            placeholder="Mín. 10 caracteres, mayúscula, número y símbolo"
            {...form.register("password")}
          />
          {form.formState.errors.password && (
            <p className="text-xs text-rose-600">{form.formState.errors.password.message}</p>
          )}
        </div>

        <Button type="submit" className="w-full" loading={form.formState.isSubmitting}>
          Crear cuenta y espacio de trabajo
        </Button>

        <p className="pt-2 text-center text-xs text-slate-500 dark:text-slate-400">
          ¿Ya tienes cuenta?{" "}
          <Link
            to="/login"
            className="font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
          >
            Iniciar sesión
          </Link>
        </p>
      </form>
    </AuthSplitShell>
  );
}

export function PasswordResetPage() {
  const [step, setStep] = useState<"request" | "confirm" | "done">("request");
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [devToken, setDevToken] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const reqForm = useForm<z.infer<typeof resetRequestSchema>>({
    resolver: zodResolver(resetRequestSchema),
  });
  const confirmForm = useForm<z.infer<typeof resetConfirmSchema>>({
    resolver: zodResolver(resetConfirmSchema),
  });

  const handleRequest = reqForm.handleSubmit(async ({ email }) => {
    setErrorMsg(null);
    try {
      const res = await authApi.requestPasswordReset(email);
      setInfoMessage(res.message);
      if (res.dev_reset_token) {
        setDevToken(res.dev_reset_token);
        confirmForm.setValue("token", res.dev_reset_token);
      }
      setStep("confirm");
    } catch (err) {
      setErrorMsg((err as Error).message);
    }
  });

  const handleConfirm = confirmForm.handleSubmit(async (values) => {
    setErrorMsg(null);
    try {
      await authApi.confirmPasswordReset(values);
      setStep("done");
    } catch (err) {
      setErrorMsg((err as Error).message);
    }
  });

  return (
    <AuthSplitShell
      title="Recuperación de contraseña"
      subtitle="Solicita un token temporal de un solo uso para restablecer el acceso."
    >
      {errorMsg && (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-950/40 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {step === "request" && (
        <form onSubmit={handleRequest} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="reset-email">Correo registrado</Label>
            <Input
              id="reset-email"
              type="email"
              placeholder="auditor@organizacion.com"
              {...reqForm.register("email")}
            />
            {reqForm.formState.errors.email && (
              <p className="text-xs text-rose-600">{reqForm.formState.errors.email.message}</p>
            )}
          </div>
          <Button type="submit" className="w-full" loading={reqForm.formState.isSubmitting}>
            Generar token de recuperación
          </Button>
          <div className="pt-2 text-center">
            <Link
              to="/login"
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-indigo-600"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Volver al inicio de sesión
            </Link>
          </div>
        </form>
      )}

      {step === "confirm" && (
        <form onSubmit={handleConfirm} className="space-y-4">
          {infoMessage && (
            <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-3.5 py-2.5 text-xs text-indigo-800 dark:border-indigo-500/30 dark:bg-indigo-950/40 dark:text-indigo-200">
              {infoMessage}
              {devToken && (
                <p className="mt-1.5 font-mono text-[11px] break-all">
                  Token local (entorno sin SMTP): <strong>{devToken}</strong>
                </p>
              )}
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="reset-token">Token de recuperación</Label>
            <Input id="reset-token" {...confirmForm.register("token")} />
            {confirmForm.formState.errors.token && (
              <p className="text-xs text-rose-600">{confirmForm.formState.errors.token.message}</p>
            )}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="reset-new-pw">Nueva contraseña</Label>
            <Input id="reset-new-pw" type="password" {...confirmForm.register("new_password")} />
            {confirmForm.formState.errors.new_password && (
              <p className="text-xs text-rose-600">
                {confirmForm.formState.errors.new_password.message}
              </p>
            )}
          </div>
          <Button type="submit" className="w-full" loading={confirmForm.formState.isSubmitting}>
            Restablecer contraseña
          </Button>
        </form>
      )}

      {step === "done" && (
        <div className="space-y-4 py-4 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-500" />
          <p className="text-sm font-semibold">Contraseña actualizada correctamente</p>
          <p className="text-xs text-slate-500">
            Todas las sesiones anteriores fueron revocadas por seguridad.
          </p>
          <Button asChild className="w-full">
            <Link to="/login">Ir al inicio de sesión</Link>
          </Button>
        </div>
      )}
    </AuthSplitShell>
  );
}
