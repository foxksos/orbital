"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import styles from "./Shell.module.css";

const LINKS = [
  { href: "/library", label: "Library" },
  { href: "/data", label: "Data" },
  { href: "/", label: "Orbits" },
  { href: "/transfer", label: "Transfers" },
  { href: "/model", label: "Model" },
];

export function NavLinks() {
  const pathname = usePathname();
  return (
    <nav className={styles.nav} aria-label="Sections">
      {LINKS.map((link) => (
        <Link
          key={link.href}
          href={link.href}
          aria-current={pathname === link.href ? "page" : undefined}
          className={styles.navLink}
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
