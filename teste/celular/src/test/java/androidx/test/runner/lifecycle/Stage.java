package androidx.test.runner.lifecycle;

/** Substituto mínimo da biblioteca androidx.test, só com o que o Robolectric chama. */
public enum Stage { PRE_ON_CREATE, CREATED, STARTED, RESUMED, PAUSED, STOPPED, RESTARTED, DESTROYED }
