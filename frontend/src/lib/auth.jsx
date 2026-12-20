import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { auth, getToken, onAuthExpired, setToken } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setTokenState] = useState(getToken());
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(Boolean(getToken()));

  const clear = useCallback(() => {
    setToken("");
    setTokenState("");
    setUser(null);
  }, []);

  useEffect(() => {
    onAuthExpired(clear);
  }, [clear]);

  useEffect(() => {
    let cancelled = false;
    if (!token) {
      setBooting(false);
      setUser(null);
      return () => {
        cancelled = true;
      };
    }
    setBooting(true);
    auth
      .me()
      .then((me) => {
        if (!cancelled) {
          setUser(me);
        }
      })
      .catch(() => {
        if (!cancelled) {
          clear();
        }
      })
      .finally(() => {
        if (!cancelled) {
          setBooting(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token, clear]);

  const login = useCallback(async (email, password) => {
    const data = await auth.login({ email, password });
    setToken(data.access_token);
    setTokenState(data.access_token);
    const me = await auth.me();
    setUser(me);
    return me;
  }, []);

  const register = useCallback(async (payload) => {
    const data = await auth.register(payload);
    setToken(data.access_token);
    setTokenState(data.access_token);
    const me = await auth.me();
    setUser(me);
    return me;
  }, []);

  const logout = useCallback(async () => {
    try {
      await auth.logout();
    } catch {
      /* signing out locally is enough */
    }
    clear();
  }, [clear]);

  const refreshUser = useCallback(async () => {
    const me = await auth.me();
    setUser(me);
    return me;
  }, []);

  const value = useMemo(
    () => ({ token, user, booting, login, register, logout, refreshUser, setUser }),
    [token, user, booting, login, register, logout, refreshUser]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
