package com.guidepins.common;

import com.guidepins.exception.ApiException;
import java.awt.image.BufferedImage;
import java.io.IOException;
import javax.imageio.ImageIO;
import javax.imageio.stream.MemoryCacheImageInputStream;
import org.springframework.http.HttpStatus;
import org.springframework.web.multipart.MultipartFile;

/** 头像与图钉配图共用的上传校验，检查实际格式与解码尺寸。 */
public final class RasterImage {
    private static final long MAX_BYTES = 5L * 1024 * 1024;

    private RasterImage() {}

    public static BufferedImage decode(MultipartFile file, String tooLargeMessage) {
        if (file.isEmpty()) throw invalid("请选择图片");
        if (file.getSize() > MAX_BYTES) throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, tooLargeMessage);
        try (var stream = file.getInputStream(); var input = new MemoryCacheImageInputStream(stream)) {
            var readers = ImageIO.getImageReaders(input);
            if (!readers.hasNext()) throw invalid("请选择有效的 JPEG 或 PNG 图片");
            var reader = readers.next();
            try {
                String format = reader.getFormatName();
                if (!format.equalsIgnoreCase("JPEG") && !format.equalsIgnoreCase("PNG")) {
                    throw invalid("仅支持 JPEG 或 PNG 图片");
                }
                reader.setInput(input, true, true);
                int width = reader.getWidth(0);
                int height = reader.getHeight(0);
                // 解码前检查像素，防止很小的文件声明异常巨大的尺寸。
                if (width < 1 || height < 1 || width > 8192 || height > 8192 || (long) width * height > 16_000_000) {
                    throw invalid("图片尺寸过大，请选择不超过 1600 万像素的图片");
                }
                return reader.read(0);
            } finally {
                reader.dispose();
            }
        } catch (IOException | IllegalArgumentException error) {
            throw invalid("图片无法读取，请重新选择 JPEG 或 PNG 图片");
        }
    }

    private static ApiException invalid(String message) {
        return new ApiException(HttpStatus.BAD_REQUEST, message);
    }
}
