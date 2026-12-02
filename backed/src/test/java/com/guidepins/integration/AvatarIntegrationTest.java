package com.guidepins.integration;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.guidepins.auth.mapper.AuthDataMapper;
import com.guidepins.auth.mapper.AvatarFileStore;
import com.guidepins.auth.service.AuthService;
import com.guidepins.exception.ApiException;
import jakarta.servlet.http.Cookie;
import java.awt.Color;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpStatus;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

/** 临时数据库和临时文件目录上验证头像鉴权、格式处理及文件／数据库的一致性。 */
@SpringBootTest(properties = {"spring.config.import=", "spring.datasource.url=${GUIDEPINS_TEST_DB_URL}",
        "spring.datasource.username=guidepins_app", "spring.datasource.password=", "guidepins.auth.cookie-secure=true"})
@AutoConfigureMockMvc
@EnabledIfEnvironmentVariable(named = "GUIDEPINS_TEST_DB_URL", matches = ".+")
class AvatarIntegrationTest {
    private static final Path DIRECTORY = Path.of("target/avatar-integration-" + UUID.randomUUID()).toAbsolutePath();
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired AuthService auth;
    @MockitoSpyBean AuthDataMapper accounts;
    @MockitoSpyBean AvatarFileStore files;

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("guidepins.avatar.root", DIRECTORY::toString);
    }

    @BeforeEach
    void resetDatabase() throws Exception {
        reset(accounts, files);
        try (var connection = DriverManager.getConnection(System.getenv("GUIDEPINS_TEST_DB_URL"), "guidepins_test_owner", "");
             var statement = connection.createStatement()) {
            statement.execute("TRUNCATE pin_guide, guide, map_pin, travel_map, auth_session, user_account, city");
        }
        Files.createDirectories(DIRECTORY);
        try (var children = Files.list(DIRECTORY)) {
            for (Path file : children.toList()) Files.delete(file);
        }
    }

    @Test
    void normalizesCropsReplacesAndRestoresFromSession() throws Exception {
        Client owner = client();
        String first = owner.upload(image(600, 200, "PNG")).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.id").value(owner.id.toString())).andReturn()
                .getResponse().getContentAsString();
        String key = json.readTree(first).path("data").path("avatarPath").asText();
        assertTrue(Files.isRegularFile(DIRECTORY.resolve(key)));
        var response = mvc.perform(get("/api/auth/avatar").cookie(owner.cookies)).andExpect(status().isOk())
                .andExpect(content().contentType("image/png")).andExpect(header().string("Cache-Control", "no-store"))
                .andReturn().getResponse();
        var decoded = ImageIO.read(new ByteArrayInputStream(response.getContentAsByteArray()));
        assertEquals(256, decoded.getWidth()); assertEquals(256, decoded.getHeight());
        assertEquals(Color.RED.getRGB(), decoded.getRGB(128, 128));
        mvc.perform(get("/api/auth/me").cookie(owner.cookies)).andExpect(jsonPath("$.data.avatarPath").value(key));
        owner.upload(image(200, 400, "JPEG")).andExpect(status().isOk());
        assertFalse(Files.exists(DIRECTORY.resolve(key)));
        assertEquals(1, fileCount());
        mvc.perform(get("/api/auth/me").cookie(owner.cookies)).andExpect(jsonPath("$.data.role").value("user"));
    }

    @Test
    void rejectsInvalidOversizedAndUnsupportedImagesWithoutChangingOldAvatar() throws Exception {
        Client owner = client();
        owner.upload(image(100, 100, "PNG")).andExpect(status().isOk());
        String old = avatar(owner);
        owner.upload(new byte[0]).andExpect(status().isBadRequest());
        owner.upload("fake PNG".getBytes()).andExpect(status().isBadRequest());
        owner.upload(image(10, 10, "GIF")).andExpect(status().isBadRequest());
        owner.upload(image(8193, 1, "PNG")).andExpect(status().isBadRequest());
        owner.upload(new byte[5 * 1024 * 1024 + 1]).andExpect(status().isPayloadTooLarge());
        assertEquals(old, avatar(owner)); assertEquals(1, fileCount());
    }

    @Test
    void requiresSessionCsrfAndNeverAcceptsAnotherOwner() throws Exception {
        Client owner = client(), other = client();
        mvc.perform(get("/api/auth/avatar")).andExpect(status().isUnauthorized());
        mvc.perform(multipart("/api/auth/avatar").file(part(image(10, 10, "PNG"))).cookie(owner.cookies))
                .andExpect(status().isForbidden());
        mvc.perform(multipart("/api/auth/avatar").file(part(image(10, 10, "PNG")))
                .cookie(owner.cookies[1]).header("X-CSRF-TOKEN", owner.csrf)).andExpect(status().isUnauthorized());
        owner.upload(image(10, 10, "PNG")).andExpect(status().isOk());
        String old = avatar(owner);
        mvc.perform(get("/api/auth/avatar").cookie(other.cookies)).andExpect(status().isNotFound());
        mvc.perform(multipart("/api/auth/avatar").file(part(image(10, 10, "PNG"))).param("userId", owner.id.toString())
                .cookie(other.cookies).header("X-CSRF-TOKEN", other.csrf)).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.id").value(other.id.toString()));
        assertEquals(old, avatar(owner)); assertEquals(2, fileCount());
    }

    @Test
    void keepsOldFileOnStorageFailureAndCleansNewFileOnDatabaseRollback() throws Exception {
        Client owner = client();
        owner.upload(image(10, 10, "PNG")).andExpect(status().isOk());
        String old = avatar(owner);
        doThrow(new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "模拟存储不可用")).when(files).save(any());
        owner.upload(image(10, 10, "PNG")).andExpect(status().isServiceUnavailable());
        assertEquals(old, avatar(owner)); assertEquals(1, fileCount());
        reset(files);
        doThrow(new IllegalStateException("模拟数据库更新失败")).when(accounts).updateAvatar(any(), anyString());
        owner.upload(image(10, 10, "PNG")).andExpect(status().isInternalServerError());
        assertEquals(old, avatar(owner)); assertEquals(1, fileCount());
        assertTrue(Files.exists(DIRECTORY.resolve(old)));
    }

    @Test
    void serializesConcurrentReplacementsAndRetainsOnlyTheCurrentFile() throws Exception {
        Client owner = client();
        byte[] bytes = image(100, 80, "PNG");
        try (var workers = Executors.newFixedThreadPool(2)) {
            Callable<Void> task = () -> { owner.upload(bytes).andExpect(status().isOk()); return null; };
            var first = workers.submit(task); var second = workers.submit(task);
            first.get(); second.get();
        }
        assertEquals(1, fileCount()); assertTrue(Files.isRegularFile(DIRECTORY.resolve(avatar(owner))));
    }

    @Test
    void refusesLegacyPathsOutsideTheAvatarDirectory() throws Exception {
        Client owner = client();
        try (var connection = DriverManager.getConnection(System.getenv("GUIDEPINS_TEST_DB_URL"), "guidepins_test_owner", "");
             var statement = connection.prepareStatement("UPDATE user_account SET avatar_path = '../../private-file' WHERE id = ?")) {
            statement.setObject(1, owner.id); statement.executeUpdate();
        }
        mvc.perform(get("/api/auth/avatar").cookie(owner.cookies)).andExpect(status().isNotFound());
    }

    private Client client() throws Exception {
        String email = UUID.randomUUID() + "@example.test";
        var identity = auth.register(email, null, "GuidePins-Test-123!");
        var login = auth.login(email, null, "GuidePins-Test-123!");
        var csrfResponse = mvc.perform(get("/api/auth/csrf")).andReturn().getResponse();
        String csrf = json.readTree(csrfResponse.getContentAsByteArray()).path("data").path("token").asText();
        return new Client(identity.id(), new Cookie[]{new Cookie("GUIDEPINS_SESSION", login.token()),
                csrfResponse.getCookie("GUIDEPINS_CSRF")}, csrf);
    }

    private String avatar(Client client) throws Exception {
        return json.readTree(mvc.perform(get("/api/auth/me").cookie(client.cookies)).andReturn()
                .getResponse().getContentAsByteArray()).path("data").path("avatarPath").asText();
    }
    private long fileCount() throws Exception { try (var stream = Files.list(DIRECTORY)) { return stream.count(); } }
    private MockMultipartFile part(byte[] bytes) { return new MockMultipartFile("file", "../ignored.png", "image/png", bytes); }
    private byte[] image(int width, int height, String format) throws Exception {
        var picture = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
        var drawing = picture.createGraphics();
        drawing.setColor(Color.BLUE); drawing.fillRect(0, 0, width, height);
        drawing.setColor(Color.RED); drawing.fillRect((width - Math.min(width, height)) / 2, 0, Math.min(width, height), height);
        drawing.dispose();
        var output = new ByteArrayOutputStream(); ImageIO.write(picture, format, output);
        return output.toByteArray();
    }
    private class Client {
        final UUID id; final Cookie[] cookies; final String csrf;
        Client(UUID id, Cookie[] cookies, String csrf) { this.id = id; this.cookies = cookies; this.csrf = csrf; }
        ResultActions upload(byte[] bytes) throws Exception {
            return mvc.perform(multipart("/api/auth/avatar").file(part(bytes)).cookie(cookies).header("X-CSRF-TOKEN", csrf));
        }
    }
}
