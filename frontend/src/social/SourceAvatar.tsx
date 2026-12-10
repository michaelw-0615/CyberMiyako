import { useState } from "react";


// ========================================
// Types
// ========================================

type SourceAvatarProps = {
    sourceId: string;
    author: string;
    platform?: string;
    size?: number;
    avatarUrl?: string;
};

type AvatarImageProps = {
    imageUrls: string[];
    author: string;
    size: number;
    platform?: string;
};


// ========================================
// Avatar configuration
// ========================================

const AVATAR_DIRECTORY = "social_avatars";

const SUPPORTED_EXTENSIONS = [
    "png",
    "jpg",
    "jpeg",
    "webp",
];


// ========================================
// Resolve avatar URLs
// ========================================

function buildAvatarUrls(
    sourceId: string,
    avatarUrl?: string,
): string[] {

    const urls: string[] = [];

    // Prefer an explicitly provided avatar URL.

    const customUrl = avatarUrl?.trim();

    if (customUrl) {

        urls.push(customUrl);
    }

    // Generate candidate URLs from the source ID.

    const normalizedId = sourceId.trim();

    if (normalizedId) {

        const baseUrl =
            import.meta.env.BASE_URL.replace(
                /\/+$/,
                "",
            );

        const encodedId =
            encodeURIComponent(normalizedId);

        for (const extension of SUPPORTED_EXTENSIONS) {

            urls.push(
                `${baseUrl}/${AVATAR_DIRECTORY}/${encodedId}.${extension}`,
            );
        }
    }

    // Remove duplicate URLs.

    return Array.from(new Set(urls));
}


// ========================================
// Avatar image renderer
// ========================================

function AvatarImage({
    imageUrls,
    author,
    size,
    platform,
}: AvatarImageProps) {

    const [imageIndex, setImageIndex] =
        useState(0);

    const imageUrl = imageUrls[imageIndex];

    const initial =
        Array.from(
            author.trim(),
        )[0]?.toUpperCase()
        || "?";


    // ========================================
    // Handle image loading failure
    // ========================================

    function handleImageError() {

        if (import.meta.env.DEV) {

            console.debug(
                `[Social Watch] Avatar image unavailable: ${imageUrl}`,
            );
        }

        setImageIndex(
            (currentIndex) => currentIndex + 1,
        );
    }


    // ========================================
    // Render avatar
    // ========================================

    return (

        <div

            className="social-source-avatar"

            data-platform={platform}

            style={{
                width: size,
                height: size,
                minWidth: size,
                minHeight: size,
                maxWidth: size,
                maxHeight: size,
                flexShrink: 0,
            }}

        >

            {imageUrl ? (

                <img

                    key={imageUrl}

                    src={imageUrl}

                    className="social-source-avatar-image"

                    alt={`${author} avatar`}

                    width={size}

                    height={size}

                    loading="lazy"

                    onError={handleImageError}

                    style={{
                        display: "block",
                        width: "100%",
                        height: "100%",
                        objectFit: "cover",
                        objectPosition: "center",
                        borderRadius: "50%",
                    }}

                />

            ) : (

                <span

                    className="social-source-avatar-fallback"

                    role="img"

                    aria-label={`${author} avatar`}

                >

                    {initial}

                </span>

            )}

        </div>
    );
}


// ========================================
// Main SourceAvatar component
// ========================================

export default function SourceAvatar({
    sourceId,
    author,
    platform,
    size = 44,
    avatarUrl,
}: SourceAvatarProps) {

    const imageUrls = buildAvatarUrls(
        sourceId,
        avatarUrl,
    );

    return (

        <AvatarImage

            key={JSON.stringify(imageUrls)}

            imageUrls={imageUrls}

            author={author}

            size={size}

            platform={platform}

        />

    );
}