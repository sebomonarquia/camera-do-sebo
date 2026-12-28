package androidx.test.platform.app;

/** Substituto mínimo da biblioteca androidx.test, só com o que o Robolectric chama. */
public class InstrumentationRegistry {
    private static android.app.Instrumentation i;
    public static void registerInstance(android.app.Instrumentation n, android.os.Bundle b) { i = n; }
    public static android.app.Instrumentation getInstrumentation() { return i; }
}
