import Image from "next/image";

/** The Agribank square mark (white frame: reads on light and dark backgrounds). */
export function BrandMark({
  size = 36,
  className,
}: {
  size?: number;
  className?: string;
}) {
  return (
    <Image
      src="/brand/agribank-mark.svg"
      alt="Agribank"
      width={size}
      height={Math.round((size * 339) / 343)}
      className={className}
      unoptimized
      priority
    />
  );
}

/** Mark + "AGRIBANK" wordmark, for light backgrounds only (the wordmark is brand red). */
export function BrandLockup({
  height = 32,
  className,
}: {
  height?: number;
  className?: string;
}) {
  return (
    <Image
      src="/brand/agribank-lockup.svg"
      alt="Agribank"
      width={Math.round((height * 2500) / 339)}
      height={height}
      className={className}
      unoptimized
      priority
    />
  );
}
