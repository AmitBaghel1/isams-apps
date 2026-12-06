"use client";

import { Fragment, createContext, useCallback, useContext, useEffect, useState } from "react";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { type DemoUser, getDemoUsers, getMe, setDemoUser } from "@/lib/api";
import { supabase } from "@/lib/supabase";

const STORAGE_KEY = "demoUser";

type DemoUserState = {
  users: DemoUser[];
  me: DemoUser | null;
  choose: (username: string) => Promise<void>;
};

const DemoUserContext = createContext<DemoUserState>({
  users: [],
  me: null,
  choose: async () => {},
});

export function useDemoUser() {
  return useContext(DemoUserContext);
}

/** Holds the role switcher's choice. A demo mechanism for localhost, not real authentication. */
export function DemoUserProvider({ children }: { children: React.ReactNode }) {
  const [users, setUsers] = useState<DemoUser[]>([]);
  const [me, setMe] = useState<DemoUser | null>(null);

  const choose = useCallback(async (username: string) => {
    setDemoUser(username);
    try {
      // The backend resolves the user and their scope; the UI only mirrors it.
      const user = await getMe();
      localStorage.setItem(STORAGE_KEY, username);
      setMe(user);
    } catch {
      setDemoUser(null);
      localStorage.removeItem(STORAGE_KEY);
      setMe(null);
    }
  }, []);

  useEffect(() => {
    if (supabase) {
      // Live site: the API says who signed in. Only the timetabler may switch demo users.
      getMe()
        .then(async (own) => {
          setMe(own);
          // Each sign-in starts as yourself, not as the last demo user switched to.
          if (own.role === "timetabler") setUsers(await getDemoUsers());
        })
        .catch(() => setMe(null));
      return;
    }
    // shortcut: loads users once; if the API was down at page load, reload the page to retry.
    getDemoUsers()
      .then((list) => {
        setUsers(list);
        const saved = localStorage.getItem(STORAGE_KEY);
        const pick = list.find((u) => u.username === saved) ?? list[0];
        if (pick) choose(pick.username);
      })
      .catch(() => setUsers([]));
  }, [choose]);

  return <DemoUserContext value={{ users, me, choose }}>{children}</DemoUserContext>;
}

export function RoleSwitcher() {
  const { users, me, choose } = useDemoUser();

  if (supabase && users.length === 0) {
    // Signed in, but not as the timetabler: no switching.
    return <span className="text-xs text-muted-foreground">{me?.display_name}</span>;
  }

  return (
    <div className="flex items-center gap-2">
      <span id="demo-user-label" className="text-xs text-muted-foreground">
        Demo user
      </span>
      <Select
        items={users.map((u) => ({ value: u.username, label: u.display_name }))}
        value={me?.username ?? null}
        onValueChange={(value) => {
          if (value) choose(value);
        }}
        disabled={users.length === 0}
      >
        <SelectTrigger aria-labelledby="demo-user-label" className="w-48">
          <SelectValue placeholder={users.length ? "Choose a user" : "Unavailable"} />
        </SelectTrigger>
        <SelectContent>
          {users.map((u) => (
            <SelectItem key={u.username} value={u.username}>
              {u.display_name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/** Remounts the screen when the demo user changes, so no screen keeps the last user's work. */
export function PerUser({ children }: { children: React.ReactNode }) {
  const { me } = useDemoUser();
  return <Fragment key={me?.username ?? ""}>{children}</Fragment>;
}
