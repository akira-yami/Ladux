package org.akira.ladux.identity.repository;

import jakarta.persistence.LockModeType;
import java.util.List;
import java.util.Optional;
import org.akira.ladux.identity.entity.User;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface UserRepository extends JpaRepository<User, Integer> {
    @EntityGraph(attributePaths = {"roles", "customer"})
    @Query("select u from User u join u.customer c where lower(c.email) = lower(:email)")
    Optional<User> findByCustomerEmail(@Param("email") String email);

    @Query("select u.id from User u")
    Page<Integer> findAllIds(Pageable pageable);

    @EntityGraph(attributePaths = {"roles"})
    @Override
    Optional<User> findById(Integer id);

    @Query("select u.id from User u where u.isActive = true")
    Page<Integer> findActiveIds(Pageable pageable);

    @EntityGraph(attributePaths = {"roles", "customer"})
    @Query("select distinct u from User u where u.id in :ids")
    List<User> findWithDetailsByIdIn(@Param("ids") java.util.List<Integer> ids);

    @EntityGraph(attributePaths = {"roles"})
    @Query("select u from User u where u.username = :username")
    Optional<User> findAuthStateByUsername(@Param("username") String username);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from User u where u.id = :id")
    Optional<User> findByIdForUpdate(@Param("id") Integer id);

    @EntityGraph(attributePaths = {"roles", "customer"})
    Optional<User> findByUsername(String username);

    boolean existsByUsername(String username);

    boolean existsByRoles_Name(org.akira.ladux.identity.enums.RoleName name);

    long countDistinctByIsActiveTrueAndRoles_Name(org.akira.ladux.identity.enums.RoleName name);

    boolean existsByUsernameAndIdNot(String username, Integer id);

    /** Tang token_version -> vo hieu hoa tuc thi moi access token cu cua user. */
    @Modifying
    @Query("update User u set u.tokenVersion = u.tokenVersion + 1 where u.id = :id")
    void incrementTokenVersion(@Param("id") Integer id);

    @EntityGraph(attributePaths = {"roles", "customer"})
    Optional<User> findByGoogleSubject(String googleSubject);

    @Query("SELECT u.id FROM User u LEFT JOIN u.customer c WHERE " +
            "(:name IS NULL AND :phone IS NULL) OR " +
            "(:name IS NOT NULL AND (LOWER(COALESCE(c.fullName, '')) LIKE LOWER(CONCAT('%', :name, '%')) " +
            "OR LOWER(u.username) LIKE LOWER(CONCAT('%', :name, '%')) " +
            "OR LOWER(COALESCE(c.email, '')) LIKE LOWER(CONCAT('%', :name, '%')))) OR " +
            "(:phone IS NOT NULL AND (c.phone LIKE CONCAT('%', :phone, '%') " +
            "OR REPLACE(c.phone, '+84', '0') LIKE CONCAT('%', :phone, '%')))")
    Page<Integer> findIdsByNameOrPhone(@Param("name") String name,
                                       @Param("phone") String phone,
                                       Pageable pageable);
}
