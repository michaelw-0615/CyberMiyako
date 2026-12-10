
import { useState } from 'react';

type SourceAvatarProps = {
    sourceId: string;
    author: string;
    platform?: string;
    size?: number;
    avatarUrl?: string;
};

type AvatarImageProps = {
    imageUrl: string;
    author: string;
    size: number;
    platform?: string;
};

function AvatarImage({
    imageUrl,
    author,
    size,
    platform,
}: AvatarImageProps) {

    const [failed, setFailed] = useState(false);

    const initial =
        Array.from(author.trim())[0]?.toUpperCase()
        || '?';

    return (

        <div
            className="social-source-avatar"

            data-platform={platform}

            style={{
                width: size,
                height: size,
            }}
        >

            {failed ? (

                <span
                    className="social-source-avatar-fallback"
                    aria-label={`${author} avatar`}
                >
                    {initial}
                </span>

            ) : (

                <img
                    src={imageUrl}

                    className="social-source-avatar-image"

                    alt={`${author} avatar`}

                    loading="lazy"

                    onError={() => setFailed(true)}
                />

            )}

        </div>
    );
}

export default function SourceAvatar({
    sourceId,
    author,
    platform,
    size = 44,
    avatarUrl,
}: SourceAvatarProps) {

    const imageUrl =

        avatarUrl?.trim()

        ||

        `${import.meta.env.BASE_URL}social-avatars/${
            encodeURIComponent(sourceId)
        }.png`;

    return (

        <AvatarImage
            key={imageUrl}
            imageUrl={imageUrl}
            author={author}
            size={size}
            platform={platform}
        />

    );
}
